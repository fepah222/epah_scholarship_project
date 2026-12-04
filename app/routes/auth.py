import hashlib, os, re, secrets, smtplib, uuid
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from flask import Blueprint, render_template, request, redirect, url_for, flash, current_app, abort
from flask_login import login_user, logout_user, current_user
from ..extensions import db
from ..models import User, StudentProfile, InstitutionProfile, UserSettings, EmailVerificationToken, PasswordResetToken
from ..uploads import save_public_image
bp=Blueprint("auth",__name__,url_prefix="/auth")
def uid(): return str(uuid.uuid4())
def digest(token): return hashlib.sha256(token.encode()).hexdigest()
def send_mail(to, subject, body):
    host=current_app.config.get("MAIL_SERVER"); sender=current_app.config.get("MAIL_DEFAULT_SENDER")
    if not host or not sender:
        current_app.logger.error("SMTP is not configured; transactional email was not sent.")
        return False
    msg=EmailMessage(); msg["Subject"]=subject; msg["From"]=sender; msg["To"]=to; msg.set_content(body)
    try:
        port=int(current_app.config.get("MAIL_PORT",587)); timeout=int(current_app.config.get("MAIL_TIMEOUT",15))
        if current_app.config.get("MAIL_USE_SSL"):
            smtp=smtplib.SMTP_SSL(host,port,timeout=timeout)
        else:
            smtp=smtplib.SMTP(host,port,timeout=timeout); smtp.ehlo()
            if current_app.config.get("MAIL_USE_TLS",True): smtp.starttls(); smtp.ehlo()
        with smtp:
            username=current_app.config.get("MAIL_USERNAME")
            if username: smtp.login(username,current_app.config.get("MAIL_PASSWORD") or "")
            smtp.send_message(msg)
        return True
    except (OSError,smtplib.SMTPException):
        current_app.logger.exception("Transactional email delivery failed."); return False
def issue_verification(user):
    raw=secrets.token_urlsafe(32)
    db.session.add(EmailVerificationToken(id=uid(),user_id=user.id,token_hash=digest(raw),expires_at=datetime.now(timezone.utc)+timedelta(hours=24)))
    link=url_for("auth.verify_email",token=raw,_external=True)
    return send_mail(user.email,"Verify your Epah Scholarship account",f"Hello {user.full_name},\n\nVerify within 24 hours: {link}\n")
def authenticate(email,password):
    user=User.query.filter_by(email=email.strip().lower()).first()
    if user and user.check_password(password) and user.email_verified and user.account_status=="active":
        user.last_login_at=datetime.now(timezone.utc); db.session.commit(); return user
    return None
@bp.route("/register",methods=["GET","POST"])
def register():
    if current_user.is_authenticated: return redirect(url_for("home"))
    if request.method=="POST":
        role=request.form.get("role","student").strip(); name=request.form.get("full_name","").strip()
        email=request.form.get("email","").strip().lower(); password=request.form.get("password",""); confirm=request.form.get("confirm_password","")
        valid=re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+",email) is not None
        if role not in ("student","institution"): flash("Choose a valid account type.","danger")
        elif not name or len(name)>140 or not valid: flash("Enter a valid name and email address.","danger")
        elif len(password)<12: flash("Your password must contain at least 12 characters.","danger")
        elif password!=confirm: flash("Your passwords do not match.","danger")
        elif User.query.filter_by(email=email).first(): flash("An account with that email already exists.","danger")
        else:
            user=User(id=uid(),full_name=name,email=email,role=role,account_status="pending",email_verified=False)
            user.set_password(password); db.session.add(user); db.session.flush()
            if role=="student":
                db.session.add(StudentProfile(id=uid(),user_id=user.id))
            else:
                institution = InstitutionProfile(
                    id=uid(), user_id=user.id, institution_name=name,
                    official_email=email,
                )
                db.session.add(institution)
                try:
                    for field, attribute, folder in (
                        ("institution_logo", "logo_path", "institution-logos"),
                        ("institution_cover", "cover_photo_path", "institution-covers"),
                    ):
                        upload = request.files.get(field)
                        if upload and upload.filename:
                            setattr(institution, attribute, save_public_image(upload, folder))
                except ValueError as error:
                    db.session.rollback()
                    flash(str(error), "danger")
                    return render_template("auth/register.html"), 400
            db.session.add(UserSettings(id=uid(),user_id=user.id)); sent=issue_verification(user); db.session.commit()
            flash("Account created. Check your email and verify before logging in." if sent else "Account saved, but verification email could not be sent. Configure SMTP and request a new link.","success" if sent else "warning")
            return redirect(url_for("auth.login"))
    return render_template("auth/register.html")
@bp.get("/verify-email/<token>")
def verify_email(token):
    record=EmailVerificationToken.query.filter_by(token_hash=digest(token),used_at=None).first()
    if not record: flash("This verification link is invalid or already used.","danger"); return redirect(url_for("auth.login"))
    now=datetime.now(timezone.utc); expiry=record.expires_at
    if expiry.tzinfo is None: expiry=expiry.replace(tzinfo=timezone.utc)
    if expiry<=now: flash("Verification link expired. Request a new one.","warning"); return redirect(url_for("auth.resend_verification"))
    user=db.session.get(User,record.user_id)
    if not user: abort(404)
    record.used_at=now; user.email_verified=True; user.account_status="active"; db.session.commit()
    flash("Email verified. You can now log in.","success"); return redirect(url_for("auth.login"))
@bp.route("/resend-verification",methods=["GET","POST"])
def resend_verification():
    if request.method=="POST":
        user=User.query.filter_by(email=request.form.get("email","").strip().lower(),email_verified=False).first()
        if user and user.account_status!="disabled":
            now=datetime.now(timezone.utc); recent=EmailVerificationToken.query.filter_by(user_id=user.id).order_by(EmailVerificationToken.created_at.desc()).first()
            created=recent.created_at if recent else None
            if created and created.tzinfo is None: created=created.replace(tzinfo=timezone.utc)
            if not created or (now-created).total_seconds()>=60: issue_verification(user); db.session.commit()
        flash("If the address needs verification, a new link will be sent when delivery is available.","info"); return redirect(url_for("auth.login"))
    return render_template("auth/resend_verification.html")
@bp.route("/forgot-password",methods=["GET","POST"])
def forgot_password():
    if request.method=="POST":
        user=User.query.filter_by(email=request.form.get("email","").strip().lower(),email_verified=True,account_status="active").first()
        if user:
            raw=secrets.token_urlsafe(32); db.session.add(PasswordResetToken(id=uid(),user_id=user.id,token_hash=digest(raw),expires_at=datetime.now(timezone.utc)+timedelta(minutes=30)))
            link=url_for("auth.reset_password",token=raw,_external=True)
            send_mail(user.email,"Reset your Epah Scholarship password",f"Reset within 30 minutes: {link}\n")
            db.session.commit()
        flash("If an eligible account exists, password reset instructions will be sent.","info"); return redirect(url_for("auth.login"))
    return render_template("auth/forgot_password.html")
@bp.route("/reset-password/<token>",methods=["GET","POST"])
def reset_password(token):
    record=PasswordResetToken.query.filter_by(token_hash=digest(token),used_at=None).first()
    if not record: flash("This reset link is invalid or already used.","danger"); return redirect(url_for("auth.forgot_password"))
    now=datetime.now(timezone.utc); expiry=record.expires_at
    if expiry.tzinfo is None: expiry=expiry.replace(tzinfo=timezone.utc)
    if expiry<=now: flash("This reset link has expired.","warning"); return redirect(url_for("auth.forgot_password"))
    if request.method=="POST":
        password=request.form.get("password","")
        if len(password)<12: flash("Password must contain at least 12 characters.","danger")
        elif password!=request.form.get("confirm_password",""): flash("Passwords do not match.","danger")
        else:
            user=db.session.get(User,record.user_id)
            if not user: abort(404)
            user.set_password(password); record.used_at=now; db.session.commit()
            flash("Password updated. Log in with your new password.","success"); return redirect(url_for("auth.login"))
    return render_template("auth/reset_password.html")
@bp.route("/login",methods=["GET","POST"])
def login():
    if request.method=="POST":
        user=authenticate(request.form.get("email",""),request.form.get("password",""))
        if user:
            login_user(user,remember=bool(request.form.get("remember")))
            return redirect(url_for({"admin":"admin.dashboard","institution":"institution.dashboard","student":"student.dashboard"}.get(user.role,"home")))
        flash("We could not sign you in. Check your email and password, and make sure your email is verified and your account is active. Your account and data have not been deleted.","danger")
    return render_template("auth/login.html",admin_login=False)
@bp.route("/admin-login",methods=["GET","POST"])
def admin_login():
    if current_user.is_authenticated and current_user.role=="admin": return redirect(url_for("admin.dashboard"))
    if request.method=="POST":
        email=request.form.get("email","").strip().lower()
        candidate=User.query.filter_by(email=email,role="admin").first()
        user=authenticate(email,request.form.get("password","")) if candidate else None
        if user and user.role=="admin":
            login_user(user,remember=bool(request.form.get("remember")))
            return redirect(url_for("admin.dashboard"))
        flash("Invalid administrator email or password, or the account is not active and verified. No account or data has been deleted.","danger")
    return render_template("auth/login.html",admin_login=True)
@bp.post("/logout")
def logout(): logout_user(); return redirect(url_for("home"))
