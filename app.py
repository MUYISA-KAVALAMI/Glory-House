import os
import sys
from flask import Flask
from flask_migrate import Migrate
from flask_bcrypt import Bcrypt
from flask_login import LoginManager
from models import db
from routes import routes
from models import User


# -------------------------------------------------
# 1️⃣ Gestion du chemin (IMPORTANT pour PyInstaller)
# -------------------------------------------------

def get_base_path():
    """
    Retourne le bon chemin pour templates et static
    - En développement → dossier du projet
    - En .exe → dossier temporaire _MEIPASS
    """
    if getattr(sys, 'frozen', False):
        # Mode .exe (PyInstaller)
        return sys._MEIPASS
    return os.path.abspath(os.path.dirname(__file__))


# -------------------------------------------------
# 2️⃣ Chemin sécurisé de la base SQLite
# -------------------------------------------------

def get_database_path():
    """
    Place la base de données dans AppData (Windows)
    pour éviter les problèmes de permission
    """
    appdata = os.getenv('LOCALAPPDATA')

    if not appdata:
        # fallback Linux / autre
        appdata = os.path.expanduser("~")

    app_folder = os.path.join(appdata, "NegoceDor")

    if not os.path.exists(app_folder):
        os.makedirs(app_folder)

    return os.path.join(app_folder, "negoce_d_or.db")


# -------------------------------------------------
# 3️⃣ Création de l'application
# -------------------------------------------------

def create_app():
    base_path = get_base_path()

    app = Flask(
        __name__,
        template_folder=os.path.join(base_path, "templates"),
        static_folder=os.path.join(base_path, "static")
    )

    # Base SQLite sécurisée
    db_path = get_database_path()
    app.config['SQLALCHEMY_DATABASE_URI'] = f"sqlite:///{db_path}"
    app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
    app.secret_key = 'your_secret_key'

    # Initialisation des extensions
    db.init_app(app)
    bcrypt = Bcrypt(app)
    migrate = Migrate(app, db)

    # Flask-Login
    login_manager = LoginManager()
    login_manager.init_app(app)
    login_manager.login_view = "routes.login"

    @login_manager.user_loader
    def load_user(user_id):
        return User.query.get(int(user_id))

    # Filtre personnalisé
    @app.template_filter('rjust')
    def rjust_filter(s, width, fillchar=' '):
        return str(s).rjust(width, fillchar)

    # Enregistrement des routes
    app.register_blueprint(routes)

    # Création automatique des tables
    with app.app_context():
        db.create_all()

    return app
