# Jobbigt

En intelligent RPA-bot som hjälper arbetssökande att hitta jobb via Arbetsförmedlingens API och automatisera ansökningsprocessen för Teamtailor-baserade annonser.

##  Funktioner
- **Smart Sökning:** Integrerad med JobTechDev API för att filtrera jobb baserat på officiella taxonomi-koder.
- **AI-genererade Brev:** Använder Google Gemini AI för att skriva personliga brev baserat på annonstext och ditt CV.
- **Automatiserad Ansökan:** Playwright-bot som navigerar genom komplexa formulär, hanterar dropdowns, kryssrutor, datumväljare och sliders.
- **Multithreading:** Kapacitet att köra flera ansökningar parallellt för effektivitet.
- **Filhantering:** Automatisk konvertering av bilder till PDF och säker uppladdning av dokument.

##  Teknikstack
- **Backend:** Python, Flask, SQLAlchemy (SQLite)
- **Automatisering:** Playwright (Python)
- **AI:** Google Gemini API 
- **Frontend:** HTML5, CSS3, JavaScript

##  Kom igång
1. Klona repot: `git clone https://github.com/lilwilly123/ai-job-bot.git`
2. Installera beroenden: `pip install -r requirements.txt`
3. Installera Playwright-webbläsare: `playwright install chromium`
4. Lägg till din Gemini API-nyckel i `app.py`.
5. Kör appen: `python app.py`