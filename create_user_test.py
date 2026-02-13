# create_test_user.py
from app import create_app # Importez la fonction create_app que nous avons définie précédemment
from models import db, User # Importez db et votre modèle User

# Créez l'instance de l'application Flask
app = create_app()

# Entrez dans le contexte de l'application
with app.app_context():
    username = input("Entrez le nom d'utilisateur pour le nouvel utilisateur de test : ")
    password = input("Entrez le mot de passe pour le nouvel utilisateur de test : ")
    role = input("Entrez le rôle pour le nouvel utilisateur (ex: admin, negociant - laissez vide pour 'negociant') : ") or 'negociant'

    # Vérifiez si l'utilisateur existe déjà
    existing_user = User.query.filter_by(username=username).first()
    if existing_user:
        print(f"Erreur : L'utilisateur '{username}' existe déjà.")
    else:
        # Créez un nouvel utilisateur
        new_user = User(username=username, role=role)
        new_user.set_password(password) # Utilisez la méthode set_password pour hasher le mot de passe

        # Ajoutez l'utilisateur à la session de la base de données
        db.session.add(new_user)
        
        try:
            # Validez la transaction
            db.session.commit()
            print(f"Utilisateur '{username}' avec le rôle '{role}' créé avec succès !")
        except Exception as e:
            # En cas d'erreur, annulez la transaction
            db.session.rollback()
            print(f"Erreur lors de la création de l'utilisateur : {e}")

