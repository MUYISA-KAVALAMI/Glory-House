from flask_sqlalchemy import SQLAlchemy
from flask_bcrypt import Bcrypt
from flask_login import UserMixin
from sqlalchemy import JSON
from datetime import datetime
from werkzeug.security import generate_password_hash # Importation explicite si non déjà là
from werkzeug.security import check_password_hash # Importation explicite si non déjà là


# Initialisation des extensions
db = SQLAlchemy()
bcrypt = Bcrypt()

# Modèle de données pour les utilisateurs
class User(UserMixin, db.Model):
    __tablename__ = 'user' # Nom de table explicite pour ForeignKey
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(100), unique=True, nullable=False)
    password_hash = db.Column(db.String(200), nullable=False)
    role = db.Column(db.String(50), default='negociant')
    permissions = db.Column(JSON, nullable=True) # Stocker les permissions sous forme de JSON

    # Relations inverse (backref) pour accéder aux factures et transactions d'un utilisateur
    factures = db.relationship('Factures', backref='utilisateur_facture', lazy=True)
    transactions_effectuees = db.relationship('Transaction', backref='utilisateur_transaction', lazy=True)


    def set_password(self, password):
        """Hash le mot de passe avant de le stocker"""
        self.password_hash = bcrypt.generate_password_hash(password).decode('utf-8')

    def check_password(self, password):
        """Vérifie si le mot de passe correspond au hash stocké"""
        return bcrypt.check_password_hash(self.password_hash, password)

    def is_admin(self):
        return self.role == 'admin'

    def has_permission(self, permission):
        """Vérifie si l'utilisateur a une permission spécifique."""
        if self.is_admin():
            return True # Les administrateurs ont accès à tout
        return self.permissions and permission in self.permissions

    def __repr__(self):
        return f'<User {self.username}>'


# Modèle de données pour les factures
class Factures(db.Model):
    __tablename__ = 'facture'
    id = db.Column(db.Integer, primary_key=True)
    date = db.Column(db.DateTime, default=datetime.utcnow)
    fournisseur = db.Column(db.String(100), nullable=False)
    cash = db.Column(db.Float, nullable=False)
    # Colonne pour l'ID de l'utilisateur qui a créé la facture
    utilisateur_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)

    # Relation directe avec les transactions de cette facture
    transactions = db.relationship('Transaction', backref='facture', lazy=True)

    def __repr__(self):
        return f"<Facture {self.id} pour {self.fournisseur}>"

# Modèle de données pour les transactions individuelles
class Transaction(db.Model):
    __tablename__ = 'transaction'

    id = db.Column(db.Integer, primary_key=True)
    facture_id = db.Column(db.Integer, db.ForeignKey('facture.id'), nullable=False)
    poid = db.Column(db.Float, nullable=False)
    densite = db.Column(db.Float, nullable=False)
    bourse = db.Column(db.Float, nullable=False)
    bonus = db.Column(db.Float, nullable=False)
    prix_unitaire = db.Column(db.Float, nullable=False)
    montant = db.Column(db.Float, nullable=False)
    # Colonne pour la date de la transaction (si différente de la date de facture ou pour une granularité)
    date = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    # Colonne pour l'ID de l'utilisateur qui a effectué cette transaction
    utilisateur_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)

    def __repr__(self):
        return f"<Transaction {self.id} - Montant: {self.montant}>"

# Modèle pour les dettes
class Dette(db.Model):
    __tablename__ = 'dette' # Nom de table explicite
    id = db.Column(db.Integer, primary_key=True)
    nom = db.Column(db.String(100), nullable=False)
    montant = db.Column(db.Float, nullable=False)
    montant_rembourse = db.Column(db.Float, default=0)
    rembourse = db.Column(db.Boolean, default=False)
    date_octroi = db.Column(db.DateTime, default=datetime.utcnow)

    paiements = db.relationship('Paiement', backref='dette', lazy=True)

    def __repr__(self):
        return f"<Dette {self.id} - {self.nom} - Montant: {self.montant}>"

# Modèle pour les paiements de dettes
class Paiement(db.Model):
    __tablename__ = 'paiement' # Nom de table explicite
    id = db.Column(db.Integer, primary_key=True)
    dette_id = db.Column(db.Integer, db.ForeignKey('dette.id'), nullable=False)
    montant = db.Column(db.Float, nullable=False)
    date = db.Column(db.DateTime, default=datetime.utcnow)

    def __repr__(self):
        return f"<Paiement {self.id} - Montant: {self.montant}>"

# Modèle pour le panier temporaire de transactions
class Panier(db.Model):
    __tablename__ = 'panier'
    id = db.Column(db.Integer, primary_key=True)
    poid = db.Column(db.Float, nullable=False)
    densite = db.Column(db.Float, nullable=False)
    bourse = db.Column(db.Float, nullable=False)
    bonus = db.Column(db.Float, nullable=False)
    prix_unitaire = db.Column(db.Float, nullable=False)
    montant = db.Column(db.Float, nullable=False)
    session_id = db.Column(db.String(100), nullable=False) # Pour lier les articles au panier d'une session

    def __repr__(self):
        return f"<Panier {self.id} - Session: {self.session_id}>"

# Modèle pour la gestion de la caisse
class Caisse(db.Model):
    __tablename__ = 'caisse' # Nom de table explicite
    id = db.Column(db.Integer, primary_key=True)
    type_transaction = db.Column(db.String(10), nullable=False) # 'entree' ou 'sortie'
    montant = db.Column(db.Float, nullable=False)
    description = db.Column(db.String(200), nullable=True) # Description peut être optionnelle
    client = db.Column(db.String(150), nullable=True) # Nom du client (optionnel)
    date_transaction = db.Column(db.DateTime, nullable=False, default=datetime.utcnow) # Utiliser utcnow pour uniformité

    def __repr__(self):
        return f"<Caisse {self.id} - {self.type_transaction} - {self.montant} - {self.client}>"