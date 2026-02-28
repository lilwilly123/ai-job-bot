import os
import io
import json
import re
import time
from datetime import datetime, timedelta, timezone

from flask import Flask, render_template, request, jsonify, session, redirect, url_for, flash, send_from_directory
from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
from PIL import Image
import fitz
import docx
import requests
from google import genai
from google.genai import types

from teamtailor_bot import ansok_teamtailor

# ==============================================================================
# 1. KONFIGURATION & INITIERING
# ==============================================================================

app = Flask(__name__)

# Säkerhetsnycklar (Dölj dessa om du hostar appen publikt!)
app.config['SECRET_KEY'] = 'DIN_FLASK_SECRET_KEY_HÄR'
API_KEY = "DIN_GEMINI_API_NYCKEL_HÄR" 

# Databas & Mappar
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///users.db' 
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
app.config['UPLOAD_FOLDER'] = 'uploads'

# Skapa uploads-mapp om den inte finns
os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)

db = SQLAlchemy(app)

# ==============================================================================
# 2. DATABASMODELLER
# ==============================================================================

class User(db.Model):
    """Sparar inloggningsuppgifter samt användarens unika CV-data och sökvägar till filer."""
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(100), unique=True, nullable=False)
    password = db.Column(db.String(200), nullable=False)
    
    cv_text = db.Column(db.Text, default="")
    cv_path = db.Column(db.String(300), default="")
    extra_paths = db.Column(db.Text, default="[]") # JSON-formaterad lista

class AppliedJob(db.Model):
    """Sparar historik över vilka jobb en användare redan har sökt."""
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, nullable=False)
    job_url = db.Column(db.String(500), nullable=False)
    date_applied = db.Column(db.DateTime, default=datetime.utcnow)

# Initiera databasen
with app.app_context():
    db.create_all()

# ==============================================================================
# 3. LADDA RESURSER (Arbetsförmedlingen API-koder)
# ==============================================================================

try:
    with open("koder.json", "r", encoding="utf-8") as f:
        TAXONOMY_KODER = json.load(f)
        print(f"[OK] Laddade in {len(TAXONOMY_KODER)} taxonomi-koder.")
except FileNotFoundError:
    TAXONOMY_KODER = {}
    print("[VARNING] koder.json saknas. Fritext-fallback kommer att användas.")

# ==============================================================================
# 4. HJÄLPFUNKTIONER
# ==============================================================================

def spara_och_konvertera(fil, prefix="dok"):
    """
    Sparar uppladdade filer säkert. 
    Om filen är en bild (.png, .jpg) konverteras den automatiskt till .pdf.
    """
    if not fil or fil.filename == '':
        return None
        
    filename = secure_filename(fil.filename)
    ext = filename.rsplit('.', 1)[-1].lower() if '.' in filename else ''
    sparad_path = os.path.join(app.config['UPLOAD_FOLDER'], f"{prefix}_{filename}")
    
    if ext in ['png', 'jpg', 'jpeg']:
        pdf_path = os.path.join(app.config['UPLOAD_FOLDER'], f"{prefix}_konverterad.pdf")
        bild = Image.open(fil)
        if bild.mode != 'RGB':
            bild = bild.convert('RGB')
        bild.save(pdf_path, "PDF", resolution=100.0)
        fil.seek(0) 
        return pdf_path
    else:
        fil.save(sparad_path)
        fil.seek(0)
        return sparad_path


def fetch_jobs(keyword_str, location_str, limit, applied_urls=None):
    """
    Hämtar platsannonser från JobTechDev (Arbetsförmedlingen).
    Översätter text-sökningar till API:ets officiella Taxonomy-koder.
    Returnerar endast annonser som inte redan sökts, sorterat så att 
    Teamtailor-annonser ligger först.
    """
    if applied_urls is None:
        applied_urls = []

    url = "https://jobsearch.api.jobtechdev.se/search"
    
    location_names = [l.strip() for l in location_str.split('|') if l.strip()] if location_str else []
    keyword_names = [k.strip() for k in keyword_str.split('|') if k.strip()] if keyword_str else []

    params = {'limit': 100}
    
    # Listor för ID-mappning
    municipality_codes = []
    region_codes = []
    field_codes = []      
    group_codes = []      
    name_codes = []       
    unmapped_text = []    

    # Mappa orter
    for loc in location_names:
        data = TAXONOMY_KODER.get(loc.lower())
        if data:
            if data['type'] == 'municipality': municipality_codes.append(data['id'])
            elif data['type'] == 'region': region_codes.append(data['id'])
        else:
            unmapped_text.append(loc)

    # Mappa yrken
    for kw in keyword_names:
        data = TAXONOMY_KODER.get(kw.lower())
        if data:
            t = data['type']
            if t == 'occupation-field': field_codes.append(data['id'])
            elif t == 'occupation-group': group_codes.append(data['id'])
            elif t == 'occupation-name': name_codes.append(data['id'])
        else:
            unmapped_text.append(kw)

    # Applicera koder i request params
    if municipality_codes: params['municipality'] = municipality_codes
    if region_codes: params['region'] = region_codes
    if field_codes: params['occupation-field'] = field_codes
    if group_codes: params['occupation-group'] = group_codes
    if name_codes: params['occupation-name'] = name_codes
    if unmapped_text: params['q'] = " ".join(unmapped_text)

    headers = {'accept': 'application/json'}
    response = requests.get(url, params=params, headers=headers)
    
    if response.status_code == 200:
        data = response.json()
        total_hits = data.get('total', {}).get('value', 0)
        jobs = data.get('hits', [])
        
        formatted_jobs = []
        for j in jobs:
            app_details = j.get('application_details', {})
            direkt_url = app_details.get('url')
            fallback_url = j.get('webpage_url')
            final_url = str(direkt_url if direkt_url else fallback_url)
            
            # Filtrera bort jobb användaren redan sökt
            if final_url in applied_urls:
                continue 
            
            formatted_jobs.append({
                'title': j.get('headline'), 
                'employer': j.get('employer', {}).get('name'), 
                'url': final_url, 
                'description': j.get('description', {}).get('text')
            })
            
        # Prioritera Teamtailor-annonser eftersom vår bot stödjer dessa
        supported_systems = ["teamtailor.com"]
        supported_jobs = []
        other_jobs = []
        
        for job in formatted_jobs:
            if any(system in job['url'].lower() for system in supported_systems):
                supported_jobs.append(job)
            else:
                other_jobs.append(job)
                
        prioritized_list = supported_jobs + other_jobs
        return prioritized_list[:limit], total_hits
        
    return [], 0


def generate_cover_letter(job, cv_text, image_parts, tone):
    """Skapar ett personligt brev via Google Gemini LLM baserat på annons & CV."""
    client = genai.Client(api_key=API_KEY)
    
    prompt = f"""
    Du är en expert på att skriva personliga brev. Skriv ett färdigt, professionellt personligt brev för rollen som {job['title']} på företaget {job['employer']}.
    
    Här är jobbannonsen:
    {job['description']}
    
    Läs mitt bifogade CV (som bilder/text) och extra info:
    Extra info: {cv_text}
    
    STRIKTA REGLER: 
    1. Skriv i en {tone} ton. Baka in relevanta erfarenheter från mitt CV.
    2. FÖRBJUDET: Skriv INGEN avsändaradress, mottagaradress, datum eller kontaktuppgifter i toppen av brevet.
    3. FÖRBJUDET: Använd ALDRIG klamrar som [Adress], [Ditt Namn], [Datum] osv.
    4. Börja brevet DIREKT med en hälsningsfras, t.ex. "Hej!".
    5. Max 3 korta stycken. Hitta inte på erfarenheter jag inte har.
    6. Skriv det som en människa runt min ålder (gissa inte ålder om det inte framgår).
    7. Skriv inte som en robot.
    8. Använd inga [] eller ().
    """
    
    contents = [prompt]
    for img in image_parts:
        contents.append(types.Part.from_bytes(data=img["data"], mime_type=img["mime_type"]))
            
    try:
        response = client.models.generate_content(model='gemma-3-27b-it', contents=contents)
        svar_text = response.text
        
        # Filtrera bort eventuella hallucinationer i formatet (som datum och klamrar)
        svar_text = re.sub(r'\[.*?\]', '', svar_text)
        svar_text = re.sub(r'^\d{4}-\d{2}-\d{2}\s*\n*', '', svar_text) 
        svar_text = svar_text.lstrip() 
        
        return svar_text
    except Exception as e:
        return f"Fel vid AI-generering: {e}"


# ==============================================================================
# 5. WEBB-ROUTES (Logga in & Registrering)
# ==============================================================================

@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        username = request.form.get('username').strip().lower()
        password = request.form.get('password')
        confirm_password = request.form.get('confirm_password')
        
        if password != confirm_password:
            flash("Lösenorden matchar inte!", "danger")
            return render_template('register.html')
        
        existing_user = User.query.filter_by(username=username).first()
        if existing_user:
            flash("Användarnamnet finns redan!", "danger")
            return render_template('register.html')
            
        hashed_pw = generate_password_hash(password)
        new_user = User(username=username, password=hashed_pw)
        db.session.add(new_user)
        db.session.commit()
        
        flash("Konto skapat! Välkommen.", "success")
        session['user_id'] = new_user.id
        session['username'] = new_user.username
        
        return redirect(url_for('index'))
    return render_template('register.html')


@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form.get('username').strip().lower()
        password = request.form.get('password')
        
        user = User.query.filter_by(username=username).first()

        if user and check_password_hash(user.password, password):
            session['user_id'] = user.id
            session['username'] = user.username
            return redirect(url_for('index'))
        else:
            flash("Fel användarnamn eller lösenord!", "danger") 
            
    return render_template('login.html')


@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('index'))


# ==============================================================================
# 6. WEBB-ROUTES (Huvudapplikationen)
# ==============================================================================

@app.route('/', methods=['GET', 'POST'])
def index():
    results = []
    search_performed = False
    total_hits = 0 
    
    current_user = None
    if 'user_id' in session:
        current_user = db.session.get(User, session['user_id']) 

    if request.method == 'POST':
        search_performed = True
        keyword = request.form.get('keyword')
        location = request.form.get('location')
        limit = int(request.form.get('limit'))
        tone = request.form.get('tone')
        cv_text = request.form.get('cv_text', '')
        cv_file = request.files.get('cv_file')
        extra_files = request.files.getlist('extra_files')

        # Spara ny CV-text
        if current_user and cv_text:
            current_user.cv_text = cv_text
            db.session.commit()

        cv_path = current_user.cv_path if current_user else "CV.pdf"
        extra_paths = json.loads(current_user.extra_paths) if current_user else []

        # Hantera ny CV-uppladdning
        if cv_file and cv_file.filename != '':
            ny_cv_path = spara_och_konvertera(cv_file, "CV") 
            if ny_cv_path:
                cv_path = ny_cv_path
                if current_user:
                    current_user.cv_path = cv_path
                    db.session.commit()

        # Hantera nya extra-dokument
        if extra_files:
            nya_extra = []
            for ef in extra_files:
                if ef and ef.filename != '':
                    ny_extra_path = spara_och_konvertera(ef, "Extra")
                    if ny_extra_path:
                        nya_extra.append(ny_extra_path)

            if nya_extra:
                extra_paths = nya_extra
                if current_user:
                    current_user.extra_paths = json.dumps(extra_paths)
                    db.session.commit()
            
            extra_paths = nya_extra
            if current_user:
                current_user.extra_paths = json.dumps(extra_paths)
                db.session.commit()

        # Cache:a sökvägar till boten
        app.config['CURRENT_CV'] = cv_path
        app.config['CURRENT_EXTRA'] = extra_paths
        
        image_parts = []
        
        def las_in_fil_till_ai(filsokvag):
            """Extrakterar text eller bilddata från PDF/Word/Bilder för AI:n."""
            nonlocal cv_text, image_parts
            try:
                with open(filsokvag, 'rb') as f:
                    file_bytes = f.read()
                filename = filsokvag.lower()
                
                if filename.endswith('.pdf'):
                    doc = fitz.open(stream=file_bytes, filetype="pdf")
                    for page in doc:
                        pix = page.get_pixmap(dpi=150)
                        image_parts.append({"data": pix.tobytes("png"), "mime_type": "image/png"})
                elif filename.endswith(('.png', '.jpg', '.jpeg')):
                    mime = "image/png" if filename.endswith('.png') else "image/jpeg"
                    image_parts.append({"data": file_bytes, "mime_type": mime})
                elif filename.endswith('.docx'):
                    doc = docx.Document(io.BytesIO(file_bytes))
                    extracted_text = "\n".join([para.text for para in doc.paragraphs])
                    cv_text += f"\n\n[Text från Word-CV]:\n{extracted_text}"
                elif filename.endswith('.txt'):
                    extracted_text = file_bytes.decode('utf-8')
                    cv_text += f"\n\n[Text från Textfil]:\n{extracted_text}"
            except Exception as e:
                print(f"[FEL] AI kunde inte läsa fil: {e}")

        if cv_file and cv_file.filename != '':
            las_in_fil_till_ai(cv_path) 
        elif current_user and current_user.cv_path:
            las_in_fil_till_ai(current_user.cv_path)

        # STÄDROBOT: Rensa gamla ansökningar i DB (äldre än 60 dagar)
        applied_urls = []
        if current_user:
            utgangsdatum = datetime.now(timezone.utc) - timedelta(days=60)
            raderade = AppliedJob.query.filter(
                AppliedJob.user_id == current_user.id, 
                AppliedJob.date_applied < utgangsdatum
            ).delete()
            
            if raderade > 0:
                db.session.commit()
                print(f"[🧹 STÄDROBOT] Raderade {raderade} gamla jobb från historiken.")

            applied_jobs = AppliedJob.query.filter_by(user_id=current_user.id).all()
            applied_urls = [job.job_url for job in applied_jobs]

        # Utför sökning och generera brev
        jobs, total_hits = fetch_jobs(keyword, location, limit, applied_urls)
        
        for job in jobs:
            letter = generate_cover_letter(job, cv_text, image_parts, tone)
            results.append({'job': job, 'letter': letter})
            time.sleep(2) # Paus för att inte överbelasta API
            
    return render_template('index.html', results=results, search_performed=search_performed, current_user=current_user, total_hits=total_hits)


@app.route('/profile', methods=['GET', 'POST'])
def profile():
    """Hanterar användarens profil, lösenordsbyten och filuppladdningar."""
    if 'user_id' not in session:
        return redirect(url_for('login'))

    user = db.session.get(User, session['user_id'])
    
    if request.method == 'POST':
        action = request.form.get('action')
        
        if action == 'update_username':
            new_username = request.form.get('new_username')
            if new_username:
                existing_user = User.query.filter_by(username=new_username.strip().lower()).first()
                if existing_user and existing_user.id != user.id:
                    flash("Användarnamnet är tyvärr redan upptaget.", "danger")
                else:
                    user.username = new_username.strip().lower() 
                    db.session.commit()
                    session['username'] = user.username
                    flash("Användarnamnet har uppdaterats!", "success")
                    
        elif action == 'update_password':
            new_pw = request.form.get('new_password')
            confirm_pw = request.form.get('confirm_password')
            if new_pw and new_pw == confirm_pw:
                user.password = generate_password_hash(new_pw)
                db.session.commit()
                flash("Lösenordet har uppdaterats!", "success")
            else:
                flash("Lösenorden matchade inte.", "danger")

        elif action == 'update_files':
            cv_file = request.files.get('cv_file')
            extra_files = request.files.getlist('extra_files')

            if cv_file and cv_file.filename != '':
                new_path = spara_och_konvertera(cv_file, "CV")
                if new_path:
                    user.cv_path = new_path

            if extra_files:
                nya_extra = []
                for ef in extra_files:
                    if ef and ef.filename != '':
                        ny_extra_path = spara_och_konvertera(ef, "Extra")
                        if ny_extra_path:
                            nya_extra.append(ny_extra_path)

                if nya_extra:
                    user.extra_paths = json.dumps(nya_extra)

            db.session.commit()
            flash("Dina dokument har uppdaterats!", "success")

    cv_filename = os.path.basename(user.cv_path) if user.cv_path else "Ingen fil uppladdad"
    extra_files = json.loads(user.extra_paths) if user.extra_paths else []
    extra_filenames = [os.path.basename(p) for p in extra_files]

    return render_template('profile.html', 
                           user=user, 
                           cv_filename=cv_filename, 
                           extra_filenames=extra_filenames)


@app.route('/view_file/<path:filename>')
def view_file(filename):
    """Visar en uppladdad fil (om inloggad)."""
    if 'user_id' not in session:
        return redirect(url_for('login'))
    return send_from_directory(app.config['UPLOAD_FOLDER'], filename)


# ==============================================================================
# 7. EXEKVERING AV AUTOMATISERING (Playwright API)
# ==============================================================================

@app.route('/start_bot', methods=['POST'])
def start_bot():
    """Tar emot anrop från frontend och triggar Playwright-boten."""
    data = request.json
    jobb_url = data.get('url')
    personligt_brev = data.get('brev')
    
    cv_fil = app.config.get('CURRENT_CV', 'CV.pdf')
    extra_filer = app.config.get('CURRENT_EXTRA', [])
    
    # Exempeldata (Denna bör idealt hämtas dynamiskt från databasen framöver)
    min_info = "Test Användare, 0700000000. Ort: Stockholm. Söker heltid. Flexibel profil."

    print(f"🚀 Triggar Playwright RPA-bot för: {jobb_url}")
    
    if 'user_id' in session:
        existing = AppliedJob.query.filter_by(user_id=session['user_id'], job_url=jobb_url).first()
        if not existing:
            new_applied = AppliedJob(user_id=session['user_id'], job_url=jobb_url)
            db.session.add(new_applied)
            db.session.commit()
            print("   [💾 Ansökan loggad i databasen]")

    try:
        ansok_teamtailor(jobb_url, personligt_brev, cv_fil, min_info, extra_filer)
        return jsonify({"status": "success", "message": "Boten har genomfört ansökan!"})
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500


if __name__ == '__main__':
    app.run(debug=True)