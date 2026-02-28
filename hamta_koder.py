import requests
import json

def fetch_all_codes():
    url = "https://taxonomy.api.jobtechdev.se/v1/taxonomy/main/concepts"
    typer = ['municipality', 'region', 'occupation-field', 'occupation-group', 'occupation-name']
    
    oversattning = {}
    
    for t in typer:
        print(f"Hämtar all data för: {t}...")
        offset = 0
        limit = 2000
        
        while True:
            params = {'type': t, 'limit': limit, 'offset': offset}
            res = requests.get(url, params=params)
            
            if res.status_code == 200:
                data = res.json()
                if not data: break 
                    
                for concept in data:
                    label = concept.get('taxonomy/preferred-label') or concept.get('preferredLabel') or concept.get('preferred-label')
                    kod_id = concept.get('taxonomy/id') or concept.get('id')
                    
                    if label and kod_id:
                        namn = label.lower().strip()
                        oversattning[namn] = {"id": kod_id, "type": t}
                
                if len(data) < limit: break
                offset += limit 
            else:
                break
                
    with open("koder.json", "w", encoding="utf-8") as f:
        json.dump(oversattning, f, ensure_ascii=False, indent=4)
        
    print(f"\n✅ SUCCESS! Laddade ner och sparade {len(oversattning)} hemliga koder i 'koder.json'!")

if __name__ == "__main__":
    fetch_all_codes()