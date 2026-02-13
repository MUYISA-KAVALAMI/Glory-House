from flask import Blueprint, render_template, request, redirect, flash, session, url_for, make_response, jsonify, send_file, current_app, abort
import os
from models import db, Transaction, Dette, Paiement, User, Caisse, Panier, Factures
from flask_login import login_user, logout_user, login_required, current_user
from functools import wraps
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import datetime, timedelta
from flask_bcrypt import Bcrypt
import uuid
import qrcode
import io
import base64
import sqlite3
import zipfile
from sqlalchemy import func, desc
routes = Blueprint('routes', __name__)

bcrypt = Bcrypt()


# Décorateur pour vérifier les permissions
def permission_required(permission):
    """
    Décorateur pour vérifier si l'utilisateur a la permission nécessaire.
    """
    def decorator(f):
        @wraps(f)
        def decorated_function(*args, **kwargs):
            if not current_user.has_permission(permission):
                flash("Accès refusé. Vous n'avez pas les permissions nécessaires.", 'danger')
                return redirect('/index')  # Rediriger vers la page d'accueil
            return f(*args, **kwargs)
        return decorated_function
    return decorator


# Route pour la page de connexion
@routes.route('/', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')

        user = User.query.filter_by(username=username).first()

        if user:
            if bcrypt.check_password_hash(user.password_hash, password):
                login_user(user)
                flash('Connexion réussie!', 'success')
                return redirect('/index')
            else:
                flash('Mot de passe incorrect.', 'danger')
        else:
            flash('Aucun utilisateur trouvé avec cet Nom.', 'danger')

    return render_template('login.html')


@routes.route('/index')
@login_required
def index():
    aujourdhui = datetime.now().date()
    
    transactions_aujourdhui = (db.session.query(Transaction, Factures)
                             .join(Factures, Transaction.facture_id == Factures.id)
                             .filter(db.func.date(Factures.date) == aujourdhui)
                             .all())
    
    yesterday = aujourdhui - timedelta(days=1)
    transactions_yesterday = (db.session.query(Transaction, Factures)
                             .join(Factures, Transaction.facture_id == Factures.id)
                             .filter(db.func.date(Factures.date) == yesterday)
                             .all())
    
    active_dettes = Dette.query.filter_by(rembourse=False).order_by(Dette.date_octroi.desc()).limit(5).all()
    
    transactions_caisse = Caisse.query.all()
    solde_caisse = sum(t.montant if t.type_transaction == 'entree' else -t.montant for t in transactions_caisse)
    derniere_maj_caisse = Caisse.query.order_by(Caisse.date_transaction.desc()).first()
    derniere_maj_caisse = derniere_maj_caisse.date_transaction if derniere_maj_caisse else None
    
    total_or_achete = db.session.query(db.func.sum(Transaction.poid)).scalar() or 0
    prix_or_gramme = 0.05 
    
    recent_transactions = (db.session.query(Transaction, Factures)
                             .join(Factures, Transaction.facture_id == Factures.id)
                             .order_by(Factures.date.desc())
                             .limit(5)
                             .all())
    
    return render_template('index.html', 
                           transactions_aujourdhui=transactions_aujourdhui,
                           transactions_yesterday=transactions_yesterday, 
                           active_dettes=active_dettes,
                           solde_caisse=solde_caisse,
                           derniere_maj_caisse=derniere_maj_caisse,
                           total_or_achete=total_or_achete,
                           prix_or_gramme=prix_or_gramme,
                           recent_transactions=recent_transactions)

                           
@routes.route('/gestion_transaction')
@login_required
@permission_required('gestion_transactions')
def gestion_transaction():
    return render_template('transaction.html')


# Fonction pour tronquer les floats (de votre code existant)
def tronquer_float(valeur, decimales):
    facteur = 10 ** decimales
    return int(valeur * facteur) / facteur

# Nouvelle version de la fonction pour convertir le nombre en lettres
def nombre_en_lettres(n):
    # La fonction gère désormais les nombres négatifs en renvoyant "Zéro"
    if not isinstance(n, (int, float)):
        return "Valeur non numérique"
    
    if n == 0:
        return "Zéro dollar"

    unites = [
        "", "un", "deux", "trois", "quatre", "cinq", "six", "sept", "huit", "neuf", 
        "dix", "onze", "douze", "treize", "quatorze", "quinze", "seize", 
        "dix-sept", "dix-huit", "dix-neuf"
    ]
    dizaines = [
        "", "", "vingt", "trente", "quarante", "cinquante", "soixante", 
        "soixante-dix", "quatre-vingt", "quatre-vingt-dix"
    ]

    def _convert_hundreds(val):
        if val == 0:
            return ""
        if val < 20:
            return unites[val]
        if val < 70:
            d, u = divmod(val, 10)
            if u == 0:
                return dizaines[d] + ("s" if d == 8 else "") # "quatre-vingts"
            elif u == 1 and d == 2: # vingt et un
                return "vingt et un"
            elif u == 1 and d == 6: # soixante et un
                return "soixante et un"
            return f"{dizaines[d]}-{unites[u]}"
        elif val < 80: # 70-79
            return f"soixante-{unites[val - 60]}" if val - 60 < 10 else f"soixante-dix-{unites[val - 70]}"
        elif val < 100: # 80-99
            if val == 80:
                return "quatre-vingts"
            return f"quatre-vingt-{unites[val - 80]}" if val - 80 < 10 else f"quatre-vingt-dix-{unites[val - 90]}"
        
        # Centaines
        c, r = divmod(val, 100)
        if c == 1:
            hundred_str = "cent"
        else:
            hundred_str = f"{unites[c]} cent"
        
        if r > 0:
            hundred_str += f" {_convert_hundreds(r)}"
        elif c > 1: # "deux cents", "trois cents"
            hundred_str += "s" 
        return hundred_str

    def _convert_group(val, unit_name):
        if val == 0:
            return ""
        if val == 1 and unit_name == "mille":
            return "mille"
        
        converted = _convert_hundreds(val)
        if converted:
            return f"{converted} {unit_name}"
        return ""

    dollars = int(abs(n))
    centimes = int(round((abs(n) - dollars) * 100))

    parts = []

    millions = dollars // 1_000_000
    if millions > 0:
        if millions == 1:
            parts.append("un million")
        else:
            parts.append(f"{_convert_hundreds(millions)} millions")
        dollars %= 1_000_000

    milliers = dollars // 1000
    if milliers > 0:
        if milliers == 1:
            parts.append("mille")
        else:
            parts.append(f"{_convert_hundreds(milliers)} mille")
        dollars %= 1000

    if dollars > 0:
        parts.append(_convert_hundreds(dollars))
    
    if not parts and centimes == 0: # Handle 0 case precisely
        return "Zéro dollar"

    result = " ".join(filter(None, parts)) # Filter out empty strings

    if result:
        result += " dollar"
        if int(n) != 1: # "un dollar", mais "deux dollars"
            result += "s"
    else: # Case like 0.50 dollars
        result = "zéro dollar"

    if centimes > 0:
        if result == "zéro dollar": # If only cents
            result = ""
        else:
            result += " et "
        
        # Convert centimes using the same logic for hundreds
        if centimes < 20:
            result += unites[centimes]
        elif centimes < 70:
            d, u = divmod(centimes, 10)
            if u == 0:
                result += dizaines[d] + ("s" if d == 8 else "")
            elif u == 1 and d == 2:
                result += "vingt et un"
            elif u == 1 and d == 6:
                result += "soixante et un"
            else:
                result += f"{dizaines[d]}-{unites[u]}"
        elif centimes < 80:
            result += f"soixante-{unites[centimes - 60]}" if centimes - 60 < 10 else f"soixante-dix-{unites[centimes - 70]}"
        elif centimes < 100:
            if centimes == 80:
                result += "quatre-vingts"
            else:
                result += f"quatre-vingt-{unites[centimes - 80]}" if centimes - 80 < 10 else f"quatre-vingt-dix-{unites[centimes - 90]}"
        
        result += " centime"
        if centimes > 1:
            result += "s"

    return result.strip().capitalize()


# Fonction pour générer le QR code en base64
def generate_qr_code_base64(data_string):
    qr = qrcode.QRCode(
        version=1,
        error_correction=qrcode.constants.ERROR_CORRECT_L,
        box_size=4,
        border=2,
    )
    qr.add_data(data_string)
    qr.make(fit=True)
    img = qr.make_image(fill_color="black", back_color="white")

    buffer = io.BytesIO()
    img.save(buffer, format="PNG")
    return base64.b64encode(buffer.getvalue()).decode('utf-8')


@routes.route('/transaction', methods=['GET', 'POST'])
@login_required
@permission_required('gestion_transactions')
def transaction():
    if 'session_id' not in session:
        session['session_id'] = str(uuid.uuid4())
    session_id = session['session_id']

    total = 0
    panier = Panier.query.filter_by(session_id=session_id).all()
    for item in panier:
        total += item.montant

    facture_data_for_modal = None 

    if request.method == 'POST':
        if 'ajouter_au_panier' in request.form:
            try:
                poid = float(request.form['poid'])
                densite = float(request.form['densite'])
                bourse = float(request.form['bourse'])
                bonus = float(request.form['bonus'])

                if poid <= 0 or densite <= 0 or bourse < 0 or bonus < 0:
                    flash("Les valeurs doivent être positives", "danger")
                    return redirect(url_for('routes.transaction'))

                prix_unitaire = ((bourse / 3 + bonus) / 92) * densite
                prix_unitaire = tronquer_float(prix_unitaire, 2)
                montant = prix_unitaire * poid
                montant = tronquer_float(montant, 1) 

                db.session.add(Panier(
                    poid=poid, densite=densite, bourse=bourse, bonus=bonus,
                    prix_unitaire=prix_unitaire, montant=montant, session_id=session_id
                ))
                db.session.commit()
                flash("Article ajouté au panier", "success")
                return redirect(url_for('routes.transaction'))

            except ValueError:
                db.session.rollback()
                flash("Valeurs invalides pour le panier.", "danger")
                return redirect(url_for('routes.transaction'))

        elif 'finaliser_transaction' in request.form:
            fournisseur = request.form.get('fournisseur')
            if not fournisseur:
                flash("Le nom du client est requis pour finaliser la transaction.", "danger")
                return redirect(url_for('routes.transaction'))

            if not panier:
                flash("Le panier est vide. Impossible de finaliser une transaction vide.", "danger")
                return redirect(url_for('routes.transaction'))

            try:
                nouvelle_facture = Factures(
                    fournisseur=fournisseur,
                    cash=total,
                    date=datetime.now(),
                    utilisateur_id=current_user.id 
                )
                db.session.add(nouvelle_facture)
                db.session.flush() 

                transactions_for_facture_list = []
                for item_panier in panier:
                    nouvelle_transaction = Transaction(
                        poid=item_panier.poid,
                        densite=item_panier.densite,
                        bourse=item_panier.bourse, # Ajout de bourse
                        bonus=item_panier.bonus,
                        prix_unitaire=item_panier.prix_unitaire, # Ajout de prix_unitaire
                        montant=item_panier.montant,
                        date=datetime.now(), 
                        facture_id=nouvelle_facture.id,
                        utilisateur_id=current_user.id 
                    )
                    db.session.add(nouvelle_transaction)
                    transactions_for_facture_list.append(nouvelle_transaction)

                    db.session.delete(item_panier)

                db.session.commit()
                flash("Transaction finalisée et facture générée !", "success")

                facture_data_string = f"Facture ID: {nouvelle_facture.id}\nClient: {nouvelle_facture.fournisseur}\nTotal: ${nouvelle_facture.cash:.2f}\nDate: {nouvelle_facture.date.strftime('%Y-%m-%d %H:%M')}"
                qr_code_base64_val = generate_qr_code_base64(facture_data_string)
                montant_en_lettres_val = nombre_en_lettres(nouvelle_facture.cash)

                facture_data_for_modal = {
                    'facture_obj': {
                        'id': nouvelle_facture.id,
                        'fournisseur': nouvelle_facture.fournisseur,
                        'cash': nouvelle_facture.cash,
                        'date': nouvelle_facture.date.strftime('%d/%m/%Y %H:%M')
                    },
                    'transactions_list': [
                        {
                            'poid': trans.poid,
                            'densite': trans.densite,
                            'bourse': trans.bourse, # Ajout ici
                            'prix_unitaire': trans.prix_unitaire, # Ajout ici
                            'montant': trans.montant
                        } for trans in transactions_for_facture_list
                    ],
                    'qr_code': qr_code_base64_val,
                    'montant_lettres': montant_en_lettres_val
                }
                
                session['last_facture_id'] = nouvelle_facture.id

            except Exception as e:
                db.session.rollback()
                flash(f"Erreur lors de la finalisation de la transaction : {str(e)}", "danger")
                facture_data_for_modal = None 
        
        elif 'modifier_article' in request.form:
            panier_id = request.form.get('panier_id')
            item_a_modifier = Panier.query.get(panier_id)
            
            if item_a_modifier and item_a_modifier.session_id == session_id:
                try:
                    item_a_modifier.poid = float(request.form['poid'])
                    item_a_modifier.densite = float(request.form['densite'])
                    item_a_modifier.bourse = float(request.form['bourse'])
                    item_a_modifier.bonus = float(request.form['bonus'])
                    
                    # Recalculer le prix unitaire et le montant
                    item_a_modifier.prix_unitaire = ((item_a_modifier.bourse / 3 + item_a_modifier.bonus) / 92) * item_a_modifier.densite
                    item_a_modifier.montant = item_a_modifier.prix_unitaire * item_a_modifier.poid
                    
                    db.session.commit()
                    flash("Article modifié avec succès.", "success")
                except ValueError:
                    db.session.rollback()
                    flash("Valeurs invalides pour la modification.", "danger")
            else:
                flash("Article non trouvé ou non autorisé.", "danger")
            
            return redirect(url_for('routes.transaction'))
        elif 'supprimer_du_panier' in request.form:
            panier_id = request.form.get('panier_id')
            item_a_supprimer = Panier.query.get(panier_id)
            if item_a_supprimer and item_a_supprimer.session_id == session_id:
                db.session.delete(item_a_supprimer)
                db.session.commit()
                flash("Article supprimé du panier.", "success")
            else:
                flash("Article non trouvé ou non autorisé.", "danger")
            return redirect(url_for('routes.transaction'))

        elif 'vider_panier' in request.form:
            Panier.query.filter_by(session_id=session_id).delete()
            db.session.commit()
            flash("Panier vidé.", "success")
            return redirect(url_for('routes.transaction'))

    panier = Panier.query.filter_by(session_id=session_id).all()
    total = sum(item.montant for item in panier) if panier else 0

    return render_template('transaction.html',
                           panier=panier,
                           total=total,
                           facture_data_for_modal=facture_data_for_modal,
                           last_facture_id=session.get('last_facture_id'))


@routes.route('/afficher_facture/<int:facture_id>', methods=['GET'])
@login_required
def afficher_facture(facture_id):
    facture_obj = Factures.query.get_or_404(facture_id)
    transactions_list = Transaction.query.filter_by(facture_id=facture_id).all()

    facture_data_string = f"Facture ID: {facture_obj.id}\nClient: {facture_obj.fournisseur}\nTotal: ${facture_obj.cash:.2f}\nDate: {facture_obj.date.strftime('%Y-%m-%d %H:%M')}"
    qr_code_base64_val = generate_qr_code_base64(facture_data_string)
    montant_en_lettres_val = nombre_en_lettres(facture_obj.cash)

    facture_details = {
        'facture_obj': {
            'id': facture_obj.id,
            'fournisseur': facture_obj.fournisseur,
            'cash': facture_obj.cash,
            'date': facture_obj.date.strftime('%d/%m/%Y %H:%M')
        },
        'transactions_list': [
            {
                'poid': trans.poid,
                'densite': trans.densite,
                'bourse': trans.bourse, # Ajout ici
                'prix_unitaire': trans.prix_unitaire, # Ajout ici
                'montant': trans.montant
            } for trans in transactions_list
        ],
        'qr_code': qr_code_base64_val,
        'montant_lettres': montant_en_lettres_val
    }
    
    return jsonify(facture_details)

@routes.route('/get_facture_details/<int:facture_id>', methods=['GET'])
@login_required
def get_facture_details(facture_id):
    facture = Factures.query.get_or_404(facture_id)
    transactions = Transaction.query.filter_by(facture_id=facture_id).all()
    
    return jsonify({
        'facture': {
            'id': facture.id,
            'fournisseur': facture.fournisseur,
            'date': facture.date.strftime('%Y-%m-%d %H:%M'),
            'cash': facture.cash
        },
        'transactions': [{
            'id': t.id,
            'poid': t.poid,
            'densite': t.densite,
            'bourse': t.bourse,
            'bonus': t.bonus,
            'prix_unitaire': t.prix_unitaire,  # Ajout du prix unitaire
            'montant': t.montant                # Ajout du montant
        } for t in transactions]
    })

@routes.route('/factures')
def factures():
    date_debut = request.args.get('date_debut')
    date_fin = request.args.get('date_fin')
    client = request.args.get('client')
    
    query = Factures.query
    if date_debut:
        query = query.filter(Factures.date >= date_debut)
    if date_fin:
        query = query.filter(Factures.date <= date_fin)
    if client:
        query = query.filter(Factures.fournisseur.ilike(f'%{client}%'))
    
    factures = query.order_by(Factures.date.desc()).all()
    return render_template('factures.html', factures=factures)

@routes.route('/update_facture/<int:facture_id>', methods=['POST'])
@login_required
@permission_required('gestion_transactions')
def update_facture(facture_id):
    try:
        data = request.get_json()
        facture = Factures.query.get_or_404(facture_id)
        
        # Mettre à jour la facture
        facture.fournisseur = data['fournisseur']
        facture.date = datetime.strptime(data['date'], '%Y-%m-%dT%H:%M')
        
        # Mettre à jour les transactions existantes et ajouter les nouvelles
        existing_trans_ids = {t.id for t in facture.transactions}
        updated_trans_ids = set()
        
        total_cash = 0
        
        for trans_data in data['transactions']:
            if trans_data['id']:  # Transaction existante
                trans = Transaction.query.get(trans_data['id'])
                if trans:
                    trans.poid = trans_data['poid']
                    trans.densite = trans_data['densite']
                    trans.bourse = trans_data['bourse']
                    trans.bonus = trans_data['bonus']
                    trans.prix_unitaire = trans_data['prix_unitaire']
                    trans.montant = trans_data['montant']
                    updated_trans_ids.add(trans.id)
                    total_cash += trans.montant
            else:  # Nouvelle transaction
                nouvelle_transaction = Transaction(
                    poid=trans_data['poid'],
                    densite=trans_data['densite'],
                    bourse=trans_data['bourse'],
                    bonus=trans_data['bonus'],
                    prix_unitaire=trans_data['prix_unitaire'],
                    montant=trans_data['montant'],
                    date=datetime.now(),
                    facture_id=facture.id,
                    utilisateur_id=current_user.id
                )
                db.session.add(nouvelle_transaction)
                total_cash += trans_data['montant']
        
        # Supprimer les transactions qui n'existent plus
        for trans_id in existing_trans_ids - updated_trans_ids:
            Transaction.query.filter_by(id=trans_id).delete()
        
        # Mettre à jour le montant total de la facture
        facture.cash = total_cash
        
        db.session.commit()
        flash('Facture modifier avec succès !', 'success')
        
        return jsonify({
            'success': True,
            'message': 'Facture mise à jour avec succès'
        })
        
    except Exception as e:
        db.session.rollback()
        return jsonify({
            'success': False,
            'message': str(e)
        }), 500

@routes.route('/delete_facture/<int:facture_id>', methods=['DELETE'])
@login_required
@permission_required('gestion_transactions')
def delete_facture(facture_id):
    try:
        facture = Factures.query.get_or_404(facture_id)
        
        # Supprimer d'abord les transactions associées
        Transaction.query.filter_by(facture_id=facture_id).delete()
        
        # Puis supprimer la facture
        db.session.delete(facture)
        db.session.commit()
        flash('Facture supprimée avec succès !', 'success')
        
        return jsonify({
            'success': True,
            'message': 'Facture supprimée avec succès'
        })
        
    except Exception as e:
        db.session.rollback()
        return jsonify({
            'success': False,
            'message': str(e)
        }), 500



@routes.route('/dettes', methods=['GET', 'POST'])
@login_required
@permission_required('gestion_dettes')
def gestion_dettes():
    last_dette = None
    last_paiement = None
    
    # Récupérer les infos de la dernière action depuis la session
    last_action_type = session.pop('last_action_type', None)
    last_action_id = session.pop('last_action_id', None)
    
    if request.method == 'POST':
        nom = request.form['nom']
        montant = float(request.form['montant'])

        # Vérifier si une dette existe déjà pour ce client (insensible à la casse)
        existing_dette = Dette.query.filter(db.func.lower(Dette.nom) == db.func.lower(nom)).first()
        
        if existing_dette:
            flash(f"Une dette existe déjà pour ce client ({existing_dette.nom}).", "danger")
            return redirect('/dettes')

        nouvelle_dette = Dette(
            nom=nom,
            montant=montant,
            montant_rembourse=0,
            rembourse=False
        )
        db.session.add(nouvelle_dette)
        db.session.commit()

        # Stocker la dernière action pour l'affichage du reçu
        session['last_action_type'] = 'dette'
        session['last_action_id'] = nouvelle_dette.id

        flash("Nouvelle dette ajoutée avec succès !", "success")
        return redirect('/dettes')
    
    if 'last_dette_id' in session:
        last_dette = Dette.query.get(session['last_dette_id'])

    if 'last_paiment_id' in session:
        last_paiement = Paiement.query.get(session['last_paiment_id'])



    dettes = Dette.query \
    .outerjoin(Paiement) \
    .group_by(Dette.id) \
    .order_by(desc(func.max(Paiement.date)), desc(Dette.date_octroi)) \
    .all()
    paiements = Paiement.query.order_by(Paiement.date.desc()).all()
    solde = sum(d.montant - d.montant_rembourse for d in dettes)
    

    return render_template('dettes.html', 
                           dettes=dettes,
                           last_paiement=last_paiement, 
                           paiements=paiements,
                           last_dette=last_dette,
                           solde=solde,
                           last_action_type=last_action_type,
                           last_action_id=last_action_id)

@routes.route('/dettes/paiement/<int:id>', methods=['POST'])
@login_required
@permission_required('gestion_dettes')
def ajouter_paiement(id):

    dette = Dette.query.get_or_404(id)
    montant_paye = float(request.form['montant'])

    paiement = Paiement(dette_id=id, montant=montant_paye)
    db.session.add(paiement)

    dette.montant_rembourse += montant_paye
    if dette.montant_rembourse > dette.montant:
        flash(f"Le montant remboursé est superieur au montant que le client nous doit", "danger")
        db.session.rollback() 
        return redirect('/dettes')
        
    elif dette.montant_rembourse >= dette.montant: 
        dette.rembourse = True
    db.session.commit()

    # Stocker la dernière action pour l'affichage du reçu
    session['last_action_type'] = 'paiement'
    session['last_action_id'] = paiement.id

    flash(f"Un paiement de {montant_paye} $ a été enregistré pour {dette.nom}.", "success")
    return redirect('/dettes')

@routes.route('/dettes/augmenter/<int:id>', methods=['POST'])
@login_required
@permission_required('gestion_dettes')
def augmenter_dette(id):

    dette = Dette.query.get_or_404(id)
    montant_augmenter = float(request.form['montant'])

    paiement = Paiement(dette_id=id, montant=(-montant_augmenter))
    db.session.add(paiement)

    dette.montant += montant_augmenter
    if dette.rembourse == True:
        dette.rembourse = False
        
    db.session.commit()

    # Stocker la dernière action pour l'affichage du reçu
    session['last_action_type'] = 'paiement'
    session['last_action_id'] = paiement.id

    flash(f"Une augmentation de {montant_augmenter} $ a été enregistré pour {dette.nom}.", "success")
    return redirect('/dettes')


@routes.route('/dettes/modifier', methods=['POST'])
@login_required
@permission_required('gestion_dettes')
def modifier_dette():
    try:
        dette_id = request.form.get('dette_id')
        nouveau_nom = request.form.get('nouveau_nom')
        nouveau_montant = float(request.form.get('nouveau_montant'))
        
        dette = Dette.query.get_or_404(dette_id)
        
        # Vérifier si le nouveau nom existe déjà pour un autre client
        if db.func.lower(nouveau_nom) != db.func.lower(dette.nom):  # Si le nom change
            existing_dette = Dette.query.filter(
                db.func.lower(Dette.nom) == db.func.lower(nouveau_nom),
                Dette.id != dette_id
            ).first()
            
            if existing_dette:
                flash(f"Une dette existe déjà pour ce client ({existing_dette.nom}).", "danger")
                return redirect('/dettes')
        
        # Calculer la différence de montant
        difference = nouveau_montant - dette.montant
        
        # Mettre à jour la dette
        dette.nom = nouveau_nom
        dette.montant = nouveau_montant
        
        # Si la dette était remboursée mais qu'on augmente le montant, la marquer comme non remboursée
        if difference > 0 and dette.rembourse:
            dette.rembourse = False
        
        db.session.commit()
        flash("Dette modifiée avec succès!", "success")
        
    except Exception as e:
        db.session.rollback()
        flash(f"Erreur lors de la modification de la dette: {str(e)}", "danger")
    
    return redirect('/dettes')


@routes.route('/dettes/modifier_paiement', methods=['POST'])
@login_required
@permission_required('gestion_dettes')
def modifier_paiement():
    try:
        paiement_id = request.form.get('paiement_id')
        nouveau_montant = float(request.form.get('nouveau_montant_paiement'))
        
        paiement = Paiement.query.get_or_404(paiement_id)
        dette = Dette.query.get(paiement.dette_id)
        
        if not dette:
            flash("Dette associée introuvable", "danger")
            return redirect('/dettes')
        
        # Calculer la différence
        ancien_montant = paiement.montant
        difference = nouveau_montant - ancien_montant
        
        # Mettre à jour le paiement
        paiement.montant = nouveau_montant
        
        # Mettre à jour la dette associée
        dette.montant_rembourse += difference
        
        # Vérifier si la dette est maintenant remboursée
        if dette.montant_rembourse >= dette.montant:
            dette.rembourse = True
        else:
            dette.rembourse = False
        
        db.session.commit()
        flash("Paiement modifié avec succès!", "success")
        
    except Exception as e:
        db.session.rollback()
        flash(f"Erreur lors de la modification du paiement: {str(e)}", "danger")
    
    return redirect('/dettes')

@routes.route('/afficher_recu_dette_paiement/<string:type_recu>/<int:id_recu>', methods=['GET'])
@login_required
@permission_required('gestion_dettes')
def afficher_recu_dette_paiement(type_recu, id_recu):
    recu_data = {}
    qr_data_string = ""
    montant_a_convertir = 0

    if type_recu == 'dette':
        dette = Dette.query.get_or_404(id_recu)
        qr_data_string = f"Dette ID: {dette.id}\nDébiteur: {dette.nom}\nMontant Octroyé: ${dette.montant:.2f}\nDate: {dette.date_octroi.strftime('%Y-%m-%d %H:%M')}\nSolde Dû: ${dette.montant - dette.montant_rembourse:.2f}"
        montant_a_convertir = dette.montant

        recu_data = {
            'type': 'dette',
            'id': dette.id,
            'nom_client': dette.nom,
            'montant_total': dette.montant,
            'montant_rembourse': dette.montant_rembourse,
            'solde_du': dette.montant - dette.montant_rembourse,
            'date': dette.date_octroi.strftime('%d/%m/%Y %H:%M'),
            'description': 'Octroi de dette'
        }
    elif type_recu == 'paiement':
        paiement = Paiement.query.get_or_404(id_recu)
        dette_associee = Dette.query.get(paiement.dette_id)
        
        nom_debiteur = dette_associee.nom if dette_associee else "Inconnu"
        solde_restant = dette_associee.montant - dette_associee.montant_rembourse if dette_associee else 0
        
        # Pour le QR code
        operation_type = "Paiement" if paiement.montant > 0 else "Augmentation"
        qr_data_string = f"{operation_type} ID: {paiement.id}\nDébiteur: {nom_debiteur}\nMontant: ${abs(paiement.montant):.2f}\nDate: {paiement.date.strftime('%Y-%m-%d %H:%M')}\nNouveau Solde: ${solde_restant:.2f}"
        
        montant_a_convertir = abs(paiement.montant)

        recu_data = {
            'type': 'paiement',
            'id': paiement.id,
            'nom_client': nom_debiteur,
            'montant_paye': abs(paiement.montant),  # Valeur absolue pour l'affichage
            'date': paiement.date.strftime('%d/%m/%Y %H:%M'),
            'solde_restant_dette': solde_restant,
            'description': 'Paiement de dette' if paiement.montant > 0 else 'Augmentation de dette',
            'operation_type': 'paiement' if paiement.montant > 0 else 'augmentation'
        }
    else:
        return jsonify({"error": "Type de reçu invalide"}), 400

    recu_data['qr_code'] = generate_qr_code_base64(qr_data_string)
    recu_data['montant_lettres'] = nombre_en_lettres(montant_a_convertir)

    return jsonify(recu_data)


@routes.route('/paiements')
@permission_required('gestion_dettes')
@login_required
def gestion_paiements():
    # Vous pourriez vouloir lister tous les paiements ici ou les paiements par dette
    # Pour l'instant, je vais lister tous les paiements comme dans votre code original
    paiements = Paiement.query.order_by(Paiement.date.desc()).all()
    return render_template('paiements.html', paiements=paiements) # Assurez-vous que paiements.html existe et gère cette variable

# Permissions par défaut selon le rôle
DEFAULT_ROLE_PERMISSIONS = {
    'admin': ['gestion_utilisateurs', 'gestion_transactions', 'gestion_dettes', 'gestion_caisse', 
              'voir_rapport_transaction', 'voir_rapport_dettes', 'voir_rapport_caisse'],
    'manager': ['gestion_transactions', 'gestion_dettes', 'gestion_caisse', 
                'voir_rapport_transaction', 'voir_rapport_dettes', 'voir_rapport_caisse'],
    'caissier': ['gestion_caisse', 'voir_rapport_caisse'],
    'negociant': ['gestion_transactions', 'voir_rapport_transaction']
}

@routes.route('/gestion_utilisateurs', methods=['GET', 'POST'])
@login_required
@permission_required('gestion_utilisateurs')
def gestion_utilisateurs():
    all_permissions = [
        'gestion_utilisateurs', 'gestion_transactions', 'gestion_dettes', 'gestion_caisse', 
        'voir_rapport_transaction', 'voir_rapport_dettes', 'voir_rapport_caisse'
    ]

    if request.method == 'POST':
        try:
            if 'ajouter_utilisateur' in request.form:
                username = request.form.get('username')
                password = request.form.get('password')
                role = request.form.get('role')

                if not username or not password or not role:
                    flash("Tous les champs sont requis.", 'danger')
                    return redirect('/gestion_utilisateurs')

                user = User.query.filter_by(username=username).first()
                if user:
                    flash("Ce nom est déjà enregistré.", 'danger')
                else:
                    permissions = DEFAULT_ROLE_PERMISSIONS.get(role, [])
                    new_user = User(username=username, role=role, permissions=permissions)
                    new_user.set_password(password)

                    db.session.add(new_user)
                    db.session.commit()
                    flash("Utilisateur ajouté avec succès!", 'success')

            elif 'modifier_utilisateur' in request.form:
                user_id = request.form.get('user_id')
                user = User.query.get_or_404(user_id)

                new_username = request.form.get('username')
                new_role = request.form.get('role')
                new_password = request.form.get('password')

                if new_username:
                    user.username = new_username
                if new_role:
                    user.role = new_role
                    user.permissions = DEFAULT_ROLE_PERMISSIONS.get(new_role, [])
                if new_password:
                    user.set_password(new_password)

                db.session.commit()
                flash("Utilisateur modifié avec succès!", 'success')

            elif 'supprimer_utilisateur' in request.form:
                user_id = request.form.get('user_id')
                user = User.query.get_or_404(user_id)

                db.session.delete(user)
                db.session.commit()
                flash("Utilisateur supprimé avec succès!", 'success')

            elif 'modifier_permissions' in request.form:
                user_id = request.form.get('user_id')
                user = User.query.get_or_404(user_id)

                permissions = request.form.getlist('permissions')
                user.permissions = permissions

                db.session.commit()
                flash("Permissions mises à jour avec succès!", 'success')

        except Exception as e:
            db.session.rollback()
            flash(f"Erreur: {str(e)}", 'danger')

        return redirect('/gestion_utilisateurs')

    utilisateurs = User.query.all()
    return render_template('gestion_utilisateurs.html', utilisateurs=utilisateurs, all_permissions=all_permissions)


@routes.route('/gestion_caisse', methods=['GET', 'POST'])
@login_required
@permission_required('gestion_caisse')
def gestion_caisse():
    if request.method == 'POST':
        try:
            type_transaction = request.form['type_transaction']
            montant = float(request.form['montant'])
            description = request.form.get('description', '')
            client = request.form.get('client', '')

            nouvelle_transaction = Caisse(
                type_transaction=type_transaction,
                montant=montant,
                description=description,
                client=client,
                date_transaction=datetime.now()
            )
            db.session.add(nouvelle_transaction)
            db.session.commit()
            flash("Transaction ajoutée avec succès!", "success")
        except Exception as e:
            db.session.rollback()
            flash(f"Erreur lors de l'ajout de la transaction: {e}", "danger")
        
        return redirect(('/gestion_caisse'))

    # Récupérer les transactions en ordre chronologique pour calculer le solde au moment de chaque transaction
    transactions_asc = Caisse.query.order_by(Caisse.date_transaction.asc()).all()
    running = 0
    for t in transactions_asc:
        running += t.montant if t.type_transaction == 'entree' else -t.montant
        # Attribuer dynamiquement le solde au moment de la transaction
        setattr(t, 'solde_at_transaction', running)

    # Afficher les transactions récentes en premier (descendant)
    transactions = list(reversed(transactions_asc))
    solde = running

    return render_template('gestion_caisse.html', transactions=transactions, solde=solde)


@routes.route('/download_db', methods=['GET'])
@login_required
def download_db():
    # Only allow admins to download the DB file
    if not current_user.is_admin():
        flash("Accès refusé. Vous devez être administrateur.", 'danger')
        return redirect(url_for('routes.index'))
    # Try to locate the sqlite file using the configured URI first
    uri = current_app.config.get('SQLALCHEMY_DATABASE_URI', '')
    candidates = []
    if uri and uri.startswith('sqlite:///'):
        rel = uri.replace('sqlite:///', '', 1)
        # If absolute path provided, use it; otherwise check common locations
        if os.path.isabs(rel):
            candidates.append(rel)
        else:
            candidates.append(os.path.join(current_app.root_path, rel))
            candidates.append(os.path.join(os.getcwd(), rel))
    # Fallback common locations
    candidates.append(os.path.join(current_app.root_path, 'negoce_d_or.db'))
    candidates.append(os.path.join(os.getcwd(), 'negoce_d_or.db'))
    # Check the Flask instance folder as the DB may be placed there
    try:
        candidates.append(os.path.join(current_app.instance_path, 'negoce_d_or.db'))
    except Exception:
        pass

    db_path = None
    for c in candidates:
        if c and os.path.exists(c):
            db_path = c
            break

    if not db_path:
        flash('Fichier de base de données introuvable. Pour créer la base SQLite, lancez :\npython -c "from app import create_app; create_app()"', 'danger')
        return redirect(url_for('routes.index'))

    # Create a ZIP archive in memory containing the .db file and a .sql dump
    try:
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        zip_name = f'negoce_d_or_{timestamp}.zip'

        zip_buffer = io.BytesIO()
        with zipfile.ZipFile(zip_buffer, 'w', zipfile.ZIP_DEFLATED) as zf:
            # add sqlite file
            with open(db_path, 'rb') as f:
                zf.writestr(os.path.basename(db_path), f.read())

            # generate SQL dump
            try:
                conn = sqlite3.connect(db_path)
                dump = '\n'.join(conn.iterdump())
                conn.close()
            except Exception as e:
                dump = f"-- Erreur lors du dump SQL: {str(e)}"

            sql_name = os.path.splitext(os.path.basename(db_path))[0] + '.sql'
            zf.writestr(sql_name, dump.encode('utf-8'))

        zip_buffer.seek(0)
        return send_file(zip_buffer, as_attachment=True, download_name=zip_name, mimetype='application/zip')
    except TypeError:
        # Fallback for older Flask versions: write a temporary zip file
        import tempfile
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        zip_name = f'negoce_d_or_{timestamp}.zip'
        tmp = tempfile.NamedTemporaryFile(delete=False, suffix='.zip')
        tmp.close()
        with zipfile.ZipFile(tmp.name, 'w', zipfile.ZIP_DEFLATED) as zf:
            with open(db_path, 'rb') as f:
                zf.writestr(os.path.basename(db_path), f.read())
            try:
                conn = sqlite3.connect(db_path)
                dump = '\n'.join(conn.iterdump())
                conn.close()
            except Exception as e:
                dump = f"-- Erreur lors du dump SQL: {str(e)}"
            sql_name = os.path.splitext(os.path.basename(db_path))[0] + '.sql'
            zf.writestr(sql_name, dump.encode('utf-8'))

        try:
            return send_file(tmp.name, as_attachment=True, attachment_filename=zip_name, mimetype='application/zip')
        finally:
            # do not remove immediately; OS or admin can clean up later if needed
            pass
    
@routes.route('/historique_transactions')
@permission_required('voir_rapport_transaction')
@login_required
def historique_transactions():
    transactions = (db.session.query(Transaction, Factures)
                    .join(Factures, Transaction.facture_id == Factures.id)
                    .order_by(Factures.date.desc())
                    .all())
    
    return render_template('historique_transactions.html', 
                         transactions=transactions)


@routes.route('/profile', methods=['GET', 'POST'])
@login_required
def profile():
    if request.method == 'POST':
        try:
            current_user.username = request.form['username']
            if request.form['password']:
                current_user.set_password(request.form['password'])
            db.session.commit()
            flash("Profil mis à jour avec succès !", 'success')
        except Exception as e:
            db.session.rollback()
            flash(f"Erreur lors de la mise à jour du profil : {str(e)}", 'danger')
    return render_template('profil.html', user=current_user)


@routes.route('/logout')
@login_required
def logout():
    logout_user()
    flash("Vous avez été déconnecté avec succès.", 'success')
    return redirect('/')
