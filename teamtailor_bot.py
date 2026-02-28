from playwright.sync_api import sync_playwright
import time
import json
import re
from google import genai
from datetime import datetime, timedelta
import os

# ==========================================
# KONFIGURATION & API
# ==========================================

API_KEY = "DIN_API_NYCKEL_HÄR" #--------Lägg in API nyckel--------


def resilient_click(page, sektion, svars_lista):
    """
    En robust funktion för att klicka på knappar, radioknappar och i dropdown-menyer.
    Om ett vanligt klick misslyckas, används JavaScript som fallback.
    """
    if not isinstance(svars_lista, list):
        svars_lista = [svars_lista]
        
    lyckade_val = []

    # 1. Försök hantera Teamtailors specifika Dropdown-menyer
    try:
        dropdown = sektion.locator("button[aria-haspopup='listbox'], button[data-common--dropdown-target]").filter(
            has_not_text=re.compile("linkedin", re.IGNORECASE)
        ).first
        if dropdown.count() > 0:
            dropdown.scroll_into_view_if_needed()
            dropdown.click(force=True)
            page.wait_for_timeout(800) # Vänta på att menyn fälls ut
            
            portal = page.locator("div[role='listbox'], ul[role='listbox'], div[role='menu'], [data-common--dropdown-content], [data-common--dropdown-target='dropdown']").filter(visible=True).first
            
            if portal.count() > 0:
                for svars_text in svars_lista:
                    svars_text_str = str(svars_text).strip()
                    
                    # Tvingar fram en EXAKT matchning (så t.ex. "Dag" inte matchar "Vardag")
                    exakt_match_regex = re.compile(r"^\s*" + re.escape(svars_text_str) + r"\s*$", re.IGNORECASE)
                    
                    alla_synliga_traffar = portal.locator("div, li, span, label, a, button").filter(
                        has_text=exakt_match_regex
                    ).filter(visible=True)
                    
                    if alla_synliga_traffar.count() > 0:
                        malet = alla_synliga_traffar.last
                        malet.scroll_into_view_if_needed()
                        page.wait_for_timeout(200)
                        malet.click(force=True)
                        page.wait_for_timeout(300)
                        lyckade_val.append(svars_text_str) 
                
                # Stäng menyn med Escape när alla val är gjorda
                page.keyboard.press("Escape") 
                page.wait_for_timeout(400)
                return lyckade_val
            
            page.keyboard.press("Escape")
            page.wait_for_timeout(300)
    except: pass

    # 2. Försök hantera vanliga Radioknappar och Checkboxar
    for svars_text in svars_lista:
        if svars_text in lyckade_val: continue
        
        svars_text_str = str(svars_text).strip()
        klickad_nu = False
        
        exakt_match_regex = re.compile(r"^\s*" + re.escape(svars_text_str) + r"\s*$", re.IGNORECASE)
        
        try:
            knapp = sektion.locator("label, .choice-input-wrapper__label, span").filter(
                has_text=exakt_match_regex
            ).first
            
            # Fallback: Klicka om alternativet BÖRJAR med svaret
            if knapp.count() == 0:
                borjar_med_regex = re.compile(r"^\s*" + re.escape(svars_text_str) + r"(?:\s|,|-|$)", re.IGNORECASE)
                knapp = sektion.locator("label, .choice-input-wrapper__label, span").filter(
                    has_text=borjar_med_regex
                ).first

            if knapp.count() > 0:
                knapp.scroll_into_view_if_needed()
                page.wait_for_timeout(200)
                knapp.click(force=True)
                lyckade_val.append(svars_text_str)
                klickad_nu = True
        except: pass
            
        # 3. JavaScript-fallback om vanliga klick blockeras av källkoden
        if not klickad_nu:
            js_kod = """
            (container, svar) => {
                const targetText = svar.toLowerCase().trim();
                const labels = Array.from(container.querySelectorAll('label, span, div.choice-text, li, div[role="option"]'));
                
                let targetLabel = labels.find(l => l.textContent.trim().toLowerCase() === targetText);
                
                if (!targetLabel) {
                    targetLabel = labels.find(l => {
                        const t = l.textContent.trim().toLowerCase();
                        return t.startsWith(targetText + ",") || t.startsWith(targetText + " ") || t.startsWith(targetText + "-");
                    });
                }
                
                if (targetLabel) {
                    targetLabel.click(); 
                    const input = targetLabel.querySelector('input') || document.getElementById(targetLabel.getAttribute('for'));
                    if (input && (input.type === 'radio' || input.type === 'checkbox')) {
                        input.checked = true;
                        input.dispatchEvent(new Event('change', { bubbles: true }));
                    }
                    return true;
                }
                return false;
            }
            """
            try:
                if sektion.evaluate(js_kod, svars_text_str):
                    page.wait_for_timeout(400)
                    lyckade_val.append(svars_text_str)
            except: pass

    return lyckade_val


def fyll_i_falt(page, css_selector, varde, faltnamn):
    """Fyller i vanliga textfält (som namn och e-post)."""
    try:
        page.locator(css_selector).first.fill(varde, timeout=2000)
        print(f"✅ Fyllde i {faltnamn}.")
    except Exception:
        pass


def be_ai_om_svar(fragor_lista, cv_text):
    """
    Skickar formulärets frågor tillsammans med kandidatens CV till 
    Google Gemini (LLM) och tvingar fram ett formaterat JSON-svar.
    """
    if not fragor_lista: return {}
    print(f"\n🧠 Frågar AI:n om {len(fragor_lista)} frågor...")
    client = genai.Client(api_key=API_KEY)
    
    prompt = f"""
    Du är en strikt assistent som fyller i jobbansökningar. 
    Här är mitt CV/min info: {cv_text}
    Här är formulärets frågor: {fragor_lista}
    
    STRIKTA REGLER FÖR DINA SVAR:
    1. EXAKTA MATCHAR KRÄVS: Om frågan har [Alternativ: ...], MÅSTE du svara med ett eller flera av dessa alternativ ordagrant. Du får ABSOLUT INTE hitta på ett eget svar.
    2. Viktigt. INGA FÖRKORTNINGAR: Om alternativen är t.ex. "Nej, ska beställa" eller "Ja, manuellt", får du ABSOLUT INTE svara med bara "Nej" eller "Ja". Hela den exakta textsträngen från alternativet måste vara med!
    3. FALLBACK FÖR ORT: Om din ort inte finns i listan av alternativ, MÅSTE du välja "Annan", "Övrigt" eller motsvarande.
    4. FALLBACK FÖR OMFATTNING: Om du söker "Heltid" men alternativet saknas, välj det högsta procenttalet (t.ex. "75-100%").
    5. Svara på samma språk som frågan.
    6. Om frågan tillåter flera svar, formatera som en lista: ["Dag", "Kväll"].
    7. Svara aldrig med "Okänt".
    8. Datum ska formateras YYYY-MM-DD. Siffror ska vara rena siffror.
    9. Svara ENDAST i rent JSON-format (frågan som nyckel, ditt valda svar som värde). Inkludera ingen markdown som ```json.
    """
    
    try:
        response = client.models.generate_content(
            model='gemma-3-27b-it',
            contents=prompt
        )
        svar_text = response.text.replace("```json", "").replace("```", "").strip()
        
        import ast
        try:
             return ast.literal_eval(svar_text)
        except:
             import json
             return json.loads(svar_text, strict=False)
             
    except Exception as e:
        print(f"⚠️ API-fel vid anrop till AI: {e}")
        return {}


def ansok_teamtailor(jobb_url, personligt_brev, cv_filsökväg, cv_text, ovriga_filer_lista=None):
    """
    Huvudfunktionen som navigerar till sidan, tolkar DOM-strukturen,
    fyller i alla uppgifter och laddar upp filer.
    """
    print(f"🤖 Startar Teamtailor-boten för: {jobb_url}")
    
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=False, slow_mo=50) # Sätt headless=True för osynlig körning
        context = browser.new_context() 
        page = context.new_page()
        page.goto(jobb_url)
        
        # --- Hantera kakor & eventuell omdirigering ---
        if "arbetsformedlingen.se" in page.url:
            try: page.locator("button", has_text="Jag godkänner alla kakor").click(timeout=2000)
            except: pass
            try:
                riktig_url = page.locator("a.apply-by-link-external").first.get_attribute("href")
                if riktig_url: page.goto(riktig_url)
            except: pass

        try:
            page.locator("button").filter(has_text=re.compile(r"Acceptera alla|Accept all|Godkänn alla", re.IGNORECASE)).first.click(timeout=3000)
        except: pass

        try:
            page.locator("a, button").filter(has_text=re.compile(r"^Ansök$|^Apply$|Ansök nu|Skicka ansökan", re.IGNORECASE)).first.click(timeout=3000)
            time.sleep(1.5)
        except: pass

        # --- SMART SKANNING AV FORMULÄRET ---
        print("\n👀 Skannar efter alla frågor och alternativ...")
        hittade_fragor = []
        
        # Stopp-lista för element vi vill ignorera eller hantera manuellt
        standard_stopp = [
            "förnamn", "first name", "efternamn", "last name", 
            "e-post", "email", "telefon", "phone", 
            "cv", "resume", "brev", "cover letter", 
            "upload", "ladda upp", "meddelande", "message", 
            "övriga dokument", "additional files", "bifoga", "attach", 
            "andra dokument", "portfolio", "profilbild", "profile picture", 
            "bild", "photo", "bild på dig själv", "video", "videofråga", "video question"
        ]

        alla_etiketter = page.locator("label, legend, .form-label").all()
        for rb in alla_etiketter:
            try:
                text = rb.inner_text().strip()
                
                # Kontrollera om fältet redan är ifyllt
                is_filled = rb.evaluate('''node => {
                    let input = document.getElementById(node.htmlFor) || node.querySelector('input, textarea');
                    if (input) {
                        if (input.type === 'file') return input.files.length > 0;
                        if (input.type === 'radio' || input.type === 'checkbox') return false;
                        if (input.type === 'range' || input.closest('[data-controller*="range"]')) return false;
                        return input.value.trim().length > 0;
                    }
                    return false;
                }''')
                
                if is_filled:
                    print(f"   [⏭️ Hoppar över redan ifyllt fält: {text}]")
                    continue

                if len(text) < 3 or any(stop_word in text.lower() for stop_word in standard_stopp): 
                    continue

                # Ta reda på HTML-typ för att styra AI:ns svar
                input_info = rb.evaluate('''node => {
                    let input = node.querySelector('input, textarea, select');
                    if (!input && node.htmlFor) { input = document.getElementById(node.htmlFor); }
                    if (!input) return { type: 'unknown', is_radio_check: false };
                    return { 
                        type: input.type, 
                        is_radio_check: (input.type === 'radio' || input.type === 'checkbox')
                    };
                }''')
                
                if input_info['is_radio_check']: 
                    continue

                # Bygg upp svarsalternativen
                sektion = rb.locator("xpath=..")
                alts = sektion.locator("label, .choice-input-wrapper__label").all_inner_texts()
                giltiga_alts = [a.strip() for a in alts if a.strip() and a.strip() != text and len(a.strip()) > 1]
                
                dropdown_btn = sektion.locator("button[data-common--dropdown-target], button[aria-haspopup='listbox']").filter(
                    has_not_text=re.compile("linkedin", re.IGNORECASE)
                ).first
                
                fraga_full = text
                
                # Formatera specifika prompts för dynamiska fält (Datum & Numeriskt)
                if input_info['type'] == 'date':
                    morgondagen = (datetime.now() + timedelta(days=1)).strftime('%Y-%m-%d')
                    fraga_full += f" [KRAV: Svara ENDAST med datumformatet YYYY-MM-DD. Om du kan börja omgående, svara med {morgondagen}. Inga ord.]"
                elif input_info['type'] == 'number':
                    fraga_full += " [KRAV: Svara ENDAST med en siffra (t.ex. '10'). Skriv absolut inga ord eller bokstäver.]"
                
                # Skanna inuti Teamtailor-dropdowns
                if dropdown_btn.count() > 0:
                    dropdown_btn.scroll_into_view_if_needed()
                    dropdown_btn.click(force=True)
                    page.wait_for_timeout(400)
                    
                    portal = page.locator("div[role='listbox'], ul[role='listbox'], div[role='menu'], [data-common--dropdown-content], [data-common--dropdown-target='dropdown']").filter(visible=True).first
                    
                    if portal.count() > 0:
                        rå_alts = portal.locator("li, div[role='option'], label, a, button[role='menuitem']").all_inner_texts()
                        rena_alts = []
                        for a in rå_alts:
                            a_ren = a.strip()
                            if a_ren and a_ren not in rena_alts and "Välj" not in a_ren and "Select" not in a_ren:
                                rena_alts.append(a_ren)
                        
                        if rena_alts:
                            fraga_full += f" [Alternativ: {', '.join(rena_alts)}]"
                    
                    page.keyboard.press("Escape")
                    page.wait_for_timeout(200)
                    
                elif giltiga_alts: 
                    fraga_full += f" [Alternativ: {', '.join(giltiga_alts)}]"
                
                if fraga_full not in hittade_fragor: 
                    hittade_fragor.append(fraga_full)

            except Exception as e:
                pass
                
        # --- HANTERA SVAR ---
        misslyckade_fragor_logg = []  
        
        if hittade_fragor:
            print(f"DEBUG: Skickar dessa frågor till AI: {hittade_fragor}")
            ai_svar = be_ai_om_svar(hittade_fragor, cv_text)
            print("\n🦾 Hanterar frågorna...")
                        
            for fraga, svar in ai_svar.items():
                fraga_str = str(fraga)
                fraga_fixad = fraga_str.replace('\\n', '\n').split('\n').split('[')
                fraga_ren = re.sub(r'\*|Obligatoriskt?|Required', '', fraga_fixad, flags=re.IGNORECASE).strip()
                
                print(f" - Bearbetar: {fraga_ren[:30]}...")
                
                try:
                    sok_strang = fraga_ren[:30].strip()
                    q_element = page.locator("label, legend, .form-label").filter(has_text=re.compile(re.escape(sok_strang), re.IGNORECASE)).first
                    
                    if q_element.count() == 0: 
                        print(f"   [⚠️ Hittade inte fältet för: '{sok_strang}...']")
                        continue
                    
                    svar_lista = svar if isinstance(svar, list) else [svar]
                    
                    sektion_bred = q_element.locator("xpath=../..")
                    if sektion_bred.count() == 0:
                        sektion_bred = q_element.locator("xpath=..")
                    
                    input_id = q_element.get_attribute("for")
                    input_falt = None
                    
                    if input_id:
                        input_falt = page.locator(f"#{input_id}").first
                    else:
                        for level in ["..", "../..", "../../.."]:
                            potentiell_input = q_element.locator(f"xpath={level}").locator("input:not([type='hidden']):not([type='radio']):not([type='checkbox']), textarea, select").first
                            if potentiell_input.count() > 0:
                                input_falt = potentiell_input
                                break

                    # Identifiera input-typen för att veta hur vi ska fylla i
                    typ = "unknown"
                    
                    is_slider = sektion_bred.locator("[data-controller*='forms--inputs--range'], input[type='range']").count() > 0
                    has_choices = sektion_bred.locator("input[type='radio'], input[type='checkbox']").count() > 0
                    has_dropdown = sektion_bred.locator("button[data-common--dropdown-target], button[aria-haspopup='listbox']").count() > 0

                    if is_slider:
                        typ = "slider"
                    elif has_dropdown or has_choices:
                        typ = "choice" 
                    elif input_falt and input_falt.count() > 0:
                        tag_name = input_falt.evaluate("node => node.tagName.toLowerCase()")
                        if tag_name == "textarea":
                            typ = "text"
                        elif tag_name == "input":
                            node_type = input_falt.evaluate("node => node.type")
                            if node_type in ["text", "number", "email", "tel", "date"]:
                                typ = node_type 
                        elif tag_name == "select":
                            typ = "select"

                    # Välj korrekt interaktionsmetod
                    if typ in ["text", "number", "email", "tel", "date"]:
                        for s in svar_lista:
                            try:
                                if not input_falt.is_visible(timeout=1000):
                                    print(f"   [⏭️ Fältet är dolt i detta skede. Hoppar över: {s}]")
                                    continue
                                    
                                input_falt.scroll_into_view_if_needed(timeout=2000)
                                svar_str = str(s).strip()
                                
                                # Korrigera ifall AI:n bröt mot reglerna
                                if typ == "date":
                                    if not re.match(r'^\d{4}-\d{2}-\d{2}$', svar_str):
                                        svar_str = (datetime.now() + timedelta(days=1)).strftime('%Y-%m-%d')
                                        print("   [⚠️ AI missade datumformatet. Tvingar in morgondagens datum.]")
                                elif typ == "number":
                                    svar_str = re.sub(r'\D', '', svar_str) 
                                    if not svar_str:
                                        svar_str = "10"
                                        print("   [⚠️ AI angav inget siffervärde. Tvingar in '10'.]")

                                # Simulera mänsklig inmatning för att undvika DOM-restriktioner
                                input_falt.focus() 
                                input_falt.fill(svar_str) 
                                page.wait_for_timeout(100) 
                                input_falt.press("Tab") 
                                
                                try:
                                    input_falt.evaluate("(node) => { node.dispatchEvent(new Event('input', { bubbles: true })); node.dispatchEvent(new Event('change', { bubbles: true })); }")
                                except: pass

                                print(f"   [✅ Skrivit: {svar_str}]")
                            except Exception as e:
                                input_falt.evaluate("(node, val) => { node.value = val; node.dispatchEvent(new Event('input', { bubbles: true })); node.dispatchEvent(new Event('change', { bubbles: true })); }", svar_str)
                                print(f"   [✅ Tvingade in värdet (JS): {svar_str}]")
                                
                    elif typ == "select":
                        for s in svar_lista:
                            input_falt.scroll_into_view_if_needed()
                            input_falt.select_option(label=str(s))
                            print(f"   [✅ Valt i rullgardin: {s}]")
                            
                    elif typ == "slider":
                        ren_siffra = re.sub(r'\D', '', str(svar_lista))
                        if ren_siffra: 
                            svar_str = ren_siffra
                            lyckades_med_siffra = False
                            try:
                                edit_zone = sektion_bred.locator("[data-action*='editNumber']").first
                                if edit_zone.count() > 0:
                                    edit_zone.click(force=True)
                                    num_input = sektion_bred.locator("input[type='number']").first
                                    num_input.wait_for(state="visible", timeout=2000)
                                    if num_input.is_visible():
                                        num_input.fill(svar_str)
                                        page.wait_for_timeout(200) 
                                        num_input.press("Enter")
                                        page.wait_for_timeout(300)
                                        print(f"   [✅ Fyllde i siffra (Slider): {svar_str}]")
                                        lyckades_med_siffra = True
                            except Exception: pass
                            
                            # JavaScript-fallback för envisa sliders
                            if not lyckades_med_siffra:
                                js_slider = """
                                (container, val) => {
                                    let numInp = container.querySelector('input[type="number"][data-forms--inputs--range-target="nrInput"]');
                                    let rangeInp = container.querySelector('input[type="range"]');
                                    let span = container.querySelector('[data-forms--inputs--range-target="value"]');
                                    if (numInp || rangeInp) {
                                        if(numInp) { numInp.value = val; numInp.dispatchEvent(new Event('input', { bubbles: true })); numInp.dispatchEvent(new Event('change', { bubbles: true })); }
                                        if(rangeInp) { rangeInp.value = val; rangeInp.dispatchEvent(new Event('input', { bubbles: true })); rangeInp.dispatchEvent(new Event('change', { bubbles: true })); }
                                        if(span) { span.innerText = val; span.classList.remove('hidden'); }
                                        return true;
                                    }
                                    return false;
                                }
                                """
                                try:
                                    if sektion_bred.evaluate(js_slider, svar_str):
                                        print(f"   [✅ Tvingade in värdet via JS (Slider): {svar_str}]")
                                except: pass

                    elif typ == "choice" or typ == "unknown":
                        lyckade_val = resilient_click(page, sektion_bred, svar_lista)
                        for s in svar_lista:
                            if str(s).strip() in lyckade_val:
                                print(f"   [✅ Klickat/valt: {s}]")
                            else:
                                print(f"   [❌ Misslyckades att interagera med: {s}]")
                                misslyckade_fragor_logg.append(f"{fraga_ren} (Kunde inte välja: {s})")

                except Exception as e:
                    print(f"   [❌ Fel vid hantering av '{fraga_ren[:15]}...': {e}]")
                    misslyckade_fragor_logg.append(fraga_ren) 
                    
        # --- SAMTYCKE ---
        print("\n✅ Klickar i samtycke...")
        try:
            page.locator("#candidate_consent_given").click(force=True, timeout=2000)
            print("   [✅ Samtycke markerat]")
        except: pass

        # --- FYLL I GRUNDUPPGIFTER ---
        # Dessa fylls i sist för att säkerställa att DOM inte laddats om under AI-processen.
        print("\n📝 Fyller i grunduppgifter...")
        fyll_i_falt(page, "input[name*='first'], input[id*='first']", "Namn", "Förnamn")
        fyll_i_falt(page, "input[name*='last'], input[id*='last']", "Efternamn", "Efternamn")
        fyll_i_falt(page, "input[type='email']", "test.anvandare@exempel.se", "E-post")
        fyll_i_falt(page, "input[type='tel']", "+46700000000", "Telefon")
        

        # --- FILUPPLADDNING ---
        print("\n📎 Laddar upp dokument på rätt plats...")
        try:
            page.wait_for_timeout(1000)
            
            # Leta specifikt efter rutan märkt "CV"
            cv_hittad = False
            cv_etiketter = page.locator("label, legend, .form-label").filter(has_text=re.compile(r"\bCV\b|Resume", re.IGNORECASE)).all()
            for label in cv_etiketter:
                sektion = label.locator("xpath=..")
                if sektion.locator("input[type='file']").count() == 0:
                    sektion = label.locator("xpath=../..")
                
                fil_input = sektion.locator("input[type='file']").first
                if fil_input.count() > 0:
                    fil_input.set_input_files(cv_filsökväg)
                    print(f"   [✅ CV uppladdat i angiven ruta]")
                    cv_hittad = True
                    break

            # Leta specifikt efter rutan märkt "Övriga dokument"
            ovrigt_etiketter = page.locator("label, legend, .form-label").filter(has_text=re.compile(r"Övrig|Additional|Bifoga", re.IGNORECASE)).all()
            for label in ovrigt_etiketter:
                sektion = label.locator("xpath=..")
                if sektion.locator("input[type='file']").count() == 0:
                    sektion = label.locator("xpath=../..")
                
                fil_input = sektion.locator("input[type='file']").first
                if fil_input.count() > 0:
                    # Använder fejk-filen från uploads-mappen
                    fil_input.set_input_files("uploads/OVRIGT.pdf")
                    print(f"   [✅ Övriga dokument uppladdade]")
                    break
                    
            # Fallback om CV-rutan har ett okänt namn
            if not cv_hittad:
                alla_fil_inputs = page.locator("input[type='file']").all()
                if len(alla_fil_inputs) == 1:
                    alla_fil_inputs.set_input_files(cv_filsökväg)
                    print("   [✅ CV uppladdat via fallback]")
                    
            page.wait_for_timeout(2000)
        except Exception as e:
            print(f"   [⚠️ Filuppladdning misslyckades: {e}]")

        # Personligt brev
        try:
            pb_label = page.locator("label, legend").filter(has_text=re.compile(r"Personligt brev|Cover letter|Message", re.IGNORECASE)).first
            if pb_label.count() > 0:
                input_id = pb_label.get_attribute("for")
                pb_input = page.locator(f"#{input_id}") if input_id else pb_label.locator("xpath=..").locator("textarea").first
                pb_input.fill(personligt_brev)
                print("   [✅ Personligt brev inklistrat]")
        except: pass

        print("\n=================================")
        print("✅ KLART! Simulering avslutad.")
        print("=================================")
        time.sleep(1) 
        browser.close()

        return misslyckade_fragor_logg 

# Körs endast om skriptet startas direkt (för utvecklingssyften)
if __name__ == "__main__":
        URL_ATT_TESTA = "https://aktiviaassistans.teamtailor.com/jobs/6796465-personlig-assistent-timvikarie-till-man-i-40-arsaldern-i-lycksele/applications/new?promotion=1866445-arbetsformedlingen" #----Länk här---
        print(f"Kör standardtest: {URL_ATT_TESTA}")

        # Skapar nödvändiga filstrukturer
        os.makedirs("uploads", exist_ok=True)
        
        TEST_CV_FIL = "uploads/CV_CV.pdf"
        with open(TEST_CV_FIL, "wb") as f:
            f.write(b"%PDF-1.1\n1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n3 0 obj\n<< /Type /Page /Parent 2 0 R /Contents 4 0 R >>\nendobj\n4 0 obj\n<< >>\nstream\nBT /F1 12 Tf 100 700 Td (CV Namn) Tj ET\nendstream\nendobj\nxref\n0 5\n0000000000 65535 f\n0000000009 00000 n\n0000000056 00000 n\n0000000111 00000 n\n0000000168 00000 n\ntrailer\n<< /Size 5 /Root 1 0 R >>\nstartxref\n230\n%%EOF")

        TEST_OVRIGT_FIL = "uploads/OVRIGT.pdf"
        with open(TEST_OVRIGT_FIL, "wb") as f:
            f.write(b"%PDF-1.1\n1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n3 0 obj\n<< /Type /Page /Parent 2 0 R /Contents 4 0 R >>\nendobj\n4 0 obj\n<< >>\nstream\nBT /F1 12 Tf 100 700 Td (Extra dokument) Tj ET\nendstream\nendobj\nxref\n0 5\n0000000000 65535 f\n0000000009 00000 n\n0000000056 00000 n\n0000000111 00000 n\n0000000168 00000 n\ntrailer\n<< /Size 5 /Root 1 0 R >>\nstartxref\n230\n%%EOF")

        TEST_BREV = "Detta är ett auto-genererat testbrev för att validera RPA-funktionen."
        MIN_INFO = "Test Användare, 25 år, 0700000000. Ort: Stockholm. Utbildning: Civilingenjör. Flexibel med uppdrag."
        
        try:
            ansok_teamtailor(URL_ATT_TESTA, TEST_BREV, TEST_CV_FIL, MIN_INFO)
        except Exception as e:
            print(f"\n❌ Testet avbröts: {e}")