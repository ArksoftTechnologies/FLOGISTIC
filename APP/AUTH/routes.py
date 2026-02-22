from flask import Blueprint, flash, redirect, url_for, render_template, request, current_app
from APP import login_manager, mail
from APP.settings import *
from APP.model import *
from flask_login import login_user, logout_user, current_user
from flask_mail import Mail, Message
from itsdangerous import URLSafeTimedSerializer

serializer = URLSafeTimedSerializer(current_app.config["SECRET_KEY"])


auth_bp = Blueprint("auth_bp", __name__, template_folder='templates', static_folder='static')

# users = User.query.all()
# for user in users:
#     print(user.username)
#     user.set_password("pass")
#     db.session.add(user)
#     db.session.commit()

# @auth_bp.route('/', methods=["GET", "POST"])
# def welcome():
#     return redirect(url_for('reps_bp.login'))

@auth_bp.errorhandler(Exception)
def handle_error(error):
    return str(error)


@auth_bp.route('/', methods=["GET", "POST"])
@auth_bp.route('/login', methods=["GET", "POST"])
def login():
    if request.method == "POST":
        # Allow login with either email or phone
        identifier = request.form['identifier']
        password = request.form['password']

        user = User.query.filter(
            (User.email == identifier) | (User.phone == identifier)
        ).first()

        if user and user.check_password(password):
            if not user.is_active:
                flash("Your account is inactive. Please contact support.", "danger")
                return redirect(url_for('auth_bp.login'))

            login_user(user)

            # Redirect based on role
            if user.role == "admin":
                return redirect(url_for('admin_bp.dashboard'))
            # elif user.role == "driver":
            #     return redirect(url_for('driver_bp.dashboard'))
            # elif user.role == "customer":
            #     return redirect(url_for('customer_bp.dashboard'))
            else:
                flash("Invalid role. Contact support.", "danger")
                return redirect(url_for('auth_bp.login'))

        flash("Invalid email/phone or password", 'danger')
        return redirect(url_for('auth_bp.login'))

    return render_template("auth/login.html", title=APP_name)


@auth_bp.route('/signup', methods=["GET", "POST"])
def signup():
    if request.method == "POST":
        full_name = request.form['full_name'].strip()
        email = request.form.get('email', '').strip() or None
        phone = request.form['phone'].strip()
        password = request.form['password']
        address = request.form.get('address', '').strip()
        role = 'admin'  # customer or driver

        # Check if email or phone already exists
        existing_user = User.query.filter(
            (User.email == email) | (User.phone == phone)
        ).first()
        if existing_user:
            flash("A user with this email or phone already exists.", "danger")
            return redirect(url_for('auth_bp.signup'))

        # Create new user
        new_user = User(
            full_name=full_name,
            email=email,
            phone=phone,
            address=address,
            role=role
        )
        new_user.set_password(password)

        db.session.add(new_user)
        db.session.commit()

        login_user(new_user)

        # Redirect based on role
        if role == "admin":
            return redirect(url_for('admin_bp.dashboard'))
        # elif role == "driver":
        #     return redirect(url_for('driver_bp.dashboard'))
        # elif role == "customer":
        #     return redirect(url_for('customer_bp.dashboard'))

    return render_template("auth/register.html", title=APP_name)

@auth_bp.route("/forget_password", methods=[ "GET", "POST" ])
def forget_password():
    if request.method == "POST":
        email = request.form.get("emails")
        user = User.query.filter_by(email=email).first()

        if user:
            token = serializer.dumps(email, salt="password-reset-salt")
            reset_url = url_for("reset_password", token=token, _external=True)

            # Send Reset Email
            # send_reset_email(emails, reset_url)

            flash("A password reset link has been sent to your emails.", "success")
            return redirect(url_for("login"))
        else:
            flash("Email not found.", "danger")

    return render_template("auth/forget-password.html", title=APP_name)


@auth_bp.route("/password-reset", methods=[ "POST" ])
def password_reset():
    data = request.form
    email = data.get("emails")

    agent = User.query.filter_by(email=email).first()
    if not agent:
        flash("Email not found", 'danger')
        return redirect(url_for('auth_bp.forget_password'))
    try:
        # Generate a unique token
        token = serializer.dumps(email, salt="password-reset-salt")

        # Send the emails with reset link
        reset_url = url_for("auth_bp.reset_password", token=token, _external=True)
        info = {
            'name': agent.name,
            'reset_link': reset_url
        }
        send_paasreset_email(agent.email, info)
    except Exception as e:
        flash(f"{e}", 'danger')
        return redirect(url_for('auth_bp.forget_password'))
    else:
        flash(f"Password reset link sent to {email}", 'success')
        return redirect(url_for('auth_bp.forget_password'))


@auth_bp.route("/reset-password/<token>", methods=[ "GET" ])
def reset_password(token):
    try:
        email = serializer.loads(token, salt="password-reset-salt", max_age=3600)  # Token expires in 1 hour
    except:
        flash(f"Invalid or expired token", 'danger')
        return redirect(url_for('auth_bp.forget_password'))
    return render_template("auth/reset_password.html", email=email, token=token, title=APP_name)


@auth_bp.route("/process_reset_password", methods=[ "POST" ])
def process_reset_password():
    data = request.form
    new_password = data.get("new_password")
    if not new_password:
        flash(f"Password is required", 'danger')
        return redirect(url_for('auth_bp.forget_password'))
    try:
        email = serializer.loads(data.get('token'), salt="password-reset-salt", max_age=3600)  # Expires in 1 hour
    except:
        flash(f"Invalid or expired token", 'danger')
        return redirect(url_for('auth_bp.forget_password'))
    else:
        agent = User.query.filter_by(email=email).first()
        if agent:
            agent.set_password(new_password)
            db.session.add(agent)
            db.session.commit()
            flash("Password reset successful", 'success')
            return redirect(url_for('auth_bp.forget_password'))
        flash("Unable to reset password", 'danger')
        return redirect(url_for('auth_bp.forget_password'))


def send_paasreset_email(email, info):
    # Render the login emails template with user data
    html_content = render_template('auth/send_password_reset_link.html', info=info, title=APP_name)
    # Send the login emails
    msg = Message(f'{APP_name}: RESET PASSWORD', recipients=[ email ])
    msg.html = html_content
    mail.send(msg)

@auth_bp.route('/logout')
def logout():
    logout_user()
    return redirect(url_for('auth_bp.login'))

@login_manager.user_loader
def load_user(user_id):
    if user_id is not None:
        return User.query.get(user_id)
    return None

@login_manager.unauthorized_handler
def unauthorized():
    flash('you must be logged in to view that page')
    return redirect(url_for('auth_bp.login'))