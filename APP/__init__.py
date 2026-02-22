from flask import Flask
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager
from flask_jwt_extended import JWTManager
from flask_migrate import Migrate
from flask_mail import Mail
from .settings import *

# Globally accessible libraries
db = SQLAlchemy()
login_manager = LoginManager()
migrate = Migrate()
mail = Mail()
jwt = JWTManager()  # ✅ JWTManager instance

def create_app():
    """Initialize the core application."""
    app = Flask(__name__, instance_relative_config=False, static_folder='static')

    # Base configuration
    app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///LOGISTIC.db'
    app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
    app.config['SECRET_KEY'] = 'ksfkaksfkskdkdkskd'

    # JWT Configuration ✅
    app.config['JWT_SECRET_KEY'] = 'super-secret-key'  # Replace with a secure value
    app.config['JWT_ACCESS_TOKEN_EXPIRES'] = 3600  # 1 hour (in seconds)

    # Mail configuration ✅
    app.config['MAIL_SERVER'] = MAIL_SERVER
    app.config['MAIL_PORT'] = 465
    app.config['MAIL_USE_SSL'] = True
    app.config['MAIL_USE_TLS'] = False
    app.config['MAIL_USERNAME'] = App_email
    app.config['MAIL_PASSWORD'] = App_password
    app.config['MAIL_DEFAULT_SENDER'] = f"{APP_name} <{App_email}>"

    # Initialize Plugins
    db.init_app(app)
    login_manager.init_app(app)
    migrate.init_app(app, db)
    mail.init_app(app)
    jwt.init_app(app)  # ✅ Init JWT

    with app.app_context():
        # Import and register blueprints
        from .ADMIN.routes import admin_bp
        from .API.routes import api_bp
        from .AUTH.routes import auth_bp

        app.register_blueprint(auth_bp)
        app.register_blueprint(api_bp, url_prefix='/api')
        app.register_blueprint(admin_bp, url_prefix='/admin')

        db.create_all()

        return app
