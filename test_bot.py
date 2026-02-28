import os
import requests
import time
import random
import concurrent.futures 
from teamtailor_bot import ansok_teamtailor

# ==============================================================================
# HJÄLPFUNKTIONER FÖR TESTMILJÖN
# ==============================================================================

def skapa_testfiler():
    """
    Skapar giltiga mock-PDF-filer för att testa filuppladdningslogiken i formulären.
    Genom att skriva en minimal PDF-header accepteras filen av frontend-valideringar.
    """
    os.makedirs("uploads", exist_ok=True)
    test_cv = "uploads/CV_CV.pdf"
    
    if not os.path.exists(test_cv):
        with open(test_cv, "wb") as f:
            f.write(b"%PDF-1.1\n1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n3 0 obj\n<< /Type /Page /Parent 2 0 R /Contents 4 0 R >>\nendobj\n4 0 obj\n<< >>\nstream\nBT /F1 12 Tf 100 700 Td (CV Test Anvandare) Tj ET\nendstream\nendobj\nxref\n0 5\n0000000000 65535 f\n0000000009 00000 n\n0000000056 00000 n\n0000000111 00000 n\n0000000168 00000 n\ntrailer\n<< /Size 5 /Root 1 0 R >>\nstartxref\n230\n%%EOF")
        print("✅ Skapade fejk-PDF (CV) för testerna.")

    test_ovrigt = "uploads/OVRIGT.pdf"
    if not os.path.exists(test_ovrigt):
        with open(test_ovrigt, "wb") as f:
            f.write(b"%PDF-1.1\n1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n3 0 obj\n<< /Type /Page /Parent 2 0 R /Contents 4 0 R >>\nendobj\n4 0 obj\n<< >>\nstream\nBT /F1 12 Tf 100 700 Td (Extra dokument test) Tj ET\nendstream\nendobj\nxref\n0 5\n0000000000 65535 f\n0000000009 00000 n\n0000000056 00000 n\n0000000111 00000 n\n0000000168 00000 n\ntrailer\n<< /Size 5 /Root 1 0 R >>\nstartxref\n230\n%%EOF")
        print("✅ Skapade fejk-PDF (Övrigt) för testerna.\n")

def hamta_test_lankar(antal=40):
    """
    Kommunicerar med JobTechDev API (Arbetsförmedlingen) för att hämta x antal 
    slumpmässiga jobbannonser som specifikt använder Teamtailor.
    """
    print(f"Hämtar {antal} nyligen inlagda Teamtailor-länkar via API...")
    url = "https://jobsearch.api.jobtechdev.se/search"
    
    alla_teamtailor_lankar = []
    offset = 0
    
    # Hämtar i batchar om 100 tills vi når önskat antal, med maxgräns på 5000 sökningar
    while len(alla_teamtailor_lankar) < antal and offset < 5000:
        params = {'limit': 100, 'offset': offset}
        headers = {'accept': 'application/json'}
        try:
            response = requests.get(url, params=params, headers=headers)
            if response.status_code == 200:
                jobs = response.json().get('hits', [])
                if not jobs: break 
                    
                for j in jobs:
                    app_url = j.get('application_details', {}).get('url', '')
                    # Filtrerar fram enbart Teamtailor-länkar
                    if app_url and 'teamtailor.com' in app_url and app_url not in alla_teamtailor_lankar:
                        # Tvingar fram direktlänken till ansökningsformuläret
                        if "/applications/new" not in app_url:
                            clean_url = app_url.split('?') # Tar bort tracking-parametrar
                            app_url = f"{clean_url}/applications/new"

                        alla_teamtailor_lankar.append(app_url)
                        if len(alla_teamtailor_lankar) >= antal: break
            else:
                break
        except Exception as e:
            print(f"API-fel: {e}")
            break
        offset += 100 
        
    random.shuffle(alla_teamtailor_lankar)
    return alla_teamtailor_lankar[:antal]

def spara_rapport(lyckade, kraschade, struliga_fragor, totalt):
    """
    Skapar en loggfil över testets utfall för enklare felsökning.
    """
    filnamn = "test_rapport.txt"
    with open(filnamn, "w", encoding="utf-8") as f:
        f.write("========================================\n")
        f.write(f"📊 RESULTAT AV MASSTEST ({totalt} annonser)\n")
        f.write("========================================\n")
        f.write(f"✅ Helt felfria ansökningar: {lyckade}\n")
        f.write(f"⚠️ Ansökningar med missade frågor: {len(struliga_fragor)}\n")
        f.write(f"❌ Totalkraschade sidor: {len(kraschade)}\n\n")

        if struliga_fragor:
            f.write("\n" + "="*40 + "\n")
            f.write("⚠️ SIDOR SOM GICK IGENOM MEN MISSADE FRÅGOR:\n")
            f.write("="*40 + "\n")
            for item in struliga_fragor:
                f.write(f"Länk: {item['url']}\n")
                f.write("Problem med dessa frågor:\n")
                for fraga in item['missade']:
                    f.write(f"  - {fraga}\n")
                f.write("-" * 40 + "\n")

        if kraschade:
            f.write("\n" + "="*40 + "\n")
            f.write("❌ SIDOR SOM TOTALKRASCHADE (Koden stannade):\n")
            f.write("="*40 + "\n")
            for fail in kraschade:
                f.write(f"Länk: {fail['url']}\n")
                f.write(f"Fel: {fail['error']}\n")
                f.write("-" * 40 + "\n")

    print(f"\n📁 Hela rapporten har sparats i filen: {filnamn}")

# ==============================================================================
# HUVUDLOGIK FÖR PARALLELL KÖRNING
# ==============================================================================

def kor_ett_jobb(url, test_brev, test_cv, test_info, test_extra):
    """
    Hanterar en enskild instans av boten. Denna funktion anropas av trådpoolen.
    """
    print(f"🚀 Startar bot för: {url}")
    try:
        missade = ansok_teamtailor(url, test_brev, test_cv, test_info, test_extra)
        if missade and len(missade) > 0:
            return {"status": "missade", "url": url, "missade": missade}
        else:
            return {"status": "success", "url": url}
    except Exception as e:
        return {"status": "fail", "url": url, "error": str(e)}

def masstesta_boten():
    """
    Initierar testmiljön, hämtar data och exekverar Playwright-skript 
    parallellt med hjälp av ThreadPoolExecutor för att optimera körtiden.
    """
    lankar = hamta_test_lankar(40) 
    skapa_testfiler()
    
    lyckade = 0
    kraschade = []
    struliga_fragor = [] 
    
    # Anonymiserad testdata för GitHub
    test_brev = "Detta är ett auto-genererat testbrev för att validera RPA-funktionen."
    test_cv = "uploads/CV_CV.pdf" 
    test_info = "Test Användare, 25 år, 0700000000. Ort: Stockholm. Flexibel med uppdrag och söker heltid."
    test_extra = []
    
    # Begränsar antalet samtidiga trådar för att undvika rate limits hos LLM-API:et och överbelastning av RAM
    MAX_SAMTIDIGA = 3 
    
    print(f"\n🚀 Startar masstest på {len(lankar)} jobb med {MAX_SAMTIDIGA} fönster samtidigt...\n")
    
    with concurrent.futures.ThreadPoolExecutor(max_workers=MAX_SAMTIDIGA) as executor:
        futures = [executor.submit(kor_ett_jobb, url, test_brev, test_cv, test_info, test_extra) for url in lankar]
        
        for future in concurrent.futures.as_completed(futures):
            resultat = future.result()
            
            if resultat["status"] == "success":
                print(f"✅ KLAR: Felfri ansökan ({resultat['url']})")
                lyckade += 1
            elif resultat["status"] == "missade":
                print(f"⚠️ KLAR: Missade {len(resultat['missade'])} frågor ({resultat['url']})")
                struliga_fragor.append(resultat)
            else:
                print(f"❌ KRASCH: ({resultat['url']}) - {resultat['error']}")
                kraschade.append(resultat)
                
            time.sleep(1) # Mikropaus för stabilitet i kö-hanteringen
        
    spara_rapport(lyckade, kraschade, struliga_fragor, len(lankar))

if __name__ == "__main__":
    masstesta_boten()