/**
 * ============================================================================
 * AI JOBB-ASSISTENT | FRONTEND LOGIK (script.js)
 * Hanterar interaktiva element såsom dubbelsidiga dropdown-menyer, 
 * state-hantering via sessionStorage, filuppladdnings-UI och animationer.
 * ============================================================================
 */

// Globalt state för valda sökparametrar
let selectedOptions = { ort: [], yrke: [] };


/* ============================================================================
   1. MENYHANTERING (Toggling & Stängning)
   ============================================================================ */

document.getElementById('user-btn')?.addEventListener('click', (e) => { e.stopPropagation(); toggleMenu('user'); });
document.getElementById('ort-btn')?.addEventListener('click', (e) => { e.stopPropagation(); toggleMenu('ort'); });
document.getElementById('yrke-btn')?.addEventListener('click', (e) => { e.stopPropagation(); toggleMenu('yrke'); });

/**
 * Växlar synligheten på en specifik meny och stänger eventuella andra öppna menyer.
 * @param {string} type - Typ av meny ('ort', 'yrke', 'user')
 */
function toggleMenu(type) {
    const allMenuTypes = ['ort', 'yrke', 'user'];
    
    // Stäng de andra menyerna
    allMenuTypes.forEach(t => {
        if (t !== type) {
            document.getElementById(`${t}-menu`)?.classList.remove('show');
            document.getElementById(`${t}-btn`)?.classList.remove('active');
        }
    });

    // Toggla den valda menyn
    document.getElementById(`${type}-menu`)?.classList.toggle('show');
    document.getElementById(`${type}-btn`)?.classList.toggle('active');
}

// Förhindra att menyer stängs om man klickar inuti dem
document.querySelectorAll('.dropdown-menu').forEach(menu => {
    menu.addEventListener('click', (e) => e.stopPropagation());
});

// Klick utanför menyer stänger dem
document.addEventListener('click', () => {
    document.querySelectorAll('.dropdown-menu').forEach(menu => menu.classList.remove('show'));
    document.querySelectorAll('.dropdown-btn').forEach(btn => btn.classList.remove('active'));
});


/* ============================================================================
   2. DROPDOWN-LOGIK (Mappning av län -> kommuner, yrkesområden -> yrken)
   ============================================================================ */

/**
 * Laddar in underkategorier (kryssrutor) baserat på vald huvudkategori.
 * @param {string} type - 'ort' eller 'yrke'
 * @param {string} category - Namnet på den valda huvudkategorin (t.ex. 'Stockholms län')
 * @param {HTMLElement} liElement - HTML-elementet som användaren klickade på
 */
function loadSubcategories(type, category, liElement) {
    // Uppdatera aktivt val i vänstra listan
    const allLis = document.querySelectorAll(`#${type}-categories li`);
    allLis.forEach(li => li.classList.remove('selected'));
    liElement.classList.add('selected');

    // Hämta data från den globala dropdownData-variabeln (laddas från data.js)
    const subItems = dropdownData[type][category] || [];
    const subItemsContainer = document.getElementById(`${type}-subitems`);
    subItemsContainer.innerHTML = ''; 

    if (subItems.length === 0) return;

    // --- Bygg "Välj alla"-kryssrutan ---
    const allSelected = subItems.every(item => selectedOptions[type].includes(item));
    const selectAllText = type === 'ort' ? 'Välj alla kommuner' : 'Välj alla yrken';
    
    const selectAllLabel = document.createElement('label'); 
    selectAllLabel.className = 'checkbox-item';
    selectAllLabel.style.borderBottom = '2px solid #e0e0e0'; 
    selectAllLabel.innerHTML = `
        <input type="checkbox" id="selectAll-${type}" ${allSelected ? 'checked' : ''} onchange="handleSelectAll('${type}', '${category}', this)">
        <span style="font-weight: normal; color: inherit;">${selectAllText}</span>
    `;
    subItemsContainer.appendChild(selectAllLabel);

    // --- Bygg individuella kryssrutor ---
    subItems.forEach(item => {
        const isChecked = selectedOptions[type].includes(item) ? 'checked' : '';
        const labelRow = document.createElement('label');
        labelRow.className = 'checkbox-item';
        labelRow.innerHTML = `
            <input type="checkbox" value="${item}" ${isChecked} onchange="handleCheckboxChange('${type}', this, '${category}')">
            <span style="font-weight: normal; color: inherit;">${item}</span>
        `;
        subItemsContainer.appendChild(labelRow);
    });
}

/**
 * Hanterar logiken när användaren klickar på "Välj alla"-knappen.
 */
function handleSelectAll(type, category, checkbox) {
    const subItems = dropdownData[type][category] || [];
    const isChecked = checkbox.checked;

    const subItemsContainer = document.getElementById(`${type}-subitems`);
    const childCheckboxes = subItemsContainer.querySelectorAll('input[type="checkbox"]:not([id^="selectAll"])');
    
    // Visuell uppdatering
    childCheckboxes.forEach(cb => cb.checked = isChecked);

    // Datamodell-uppdatering
    if (isChecked) {
        subItems.forEach(item => {
            if (!selectedOptions[type].includes(item)) selectedOptions[type].push(item);
        });
    } else {
        selectedOptions[type] = selectedOptions[type].filter(item => !subItems.includes(item));
    }
    updateButtonAndInput(type);
}

/**
 * Hanterar när en enskild kryssruta (underkategori) bockas ur/i.
 */
function handleCheckboxChange(type, checkbox, category) {
    const val = checkbox.value;
    if (checkbox.checked) {
        if (!selectedOptions[type].includes(val)) selectedOptions[type].push(val);
    } else {
        selectedOptions[type] = selectedOptions[type].filter(item => item !== val);
    }

    // Uppdatera state för "Välj alla"-rutan dynamiskt
    const subItems = dropdownData[type][category] || [];
    const allSelected = subItems.length > 0 && subItems.every(item => selectedOptions[type].includes(item));
    const selectAllBox = document.getElementById(`selectAll-${type}`);
    if (selectAllBox) selectAllBox.checked = allSelected;

    updateButtonAndInput(type);
}

/**
 * Sätter en visuell markör på huvudkategorier som innehåller aktiva val.
 */
function updateCategoryIndicators(type) {
    if (typeof dropdownData === 'undefined') return;

    const listItems = document.querySelectorAll(`#${type}-categories li`);
    listItems.forEach(li => {
        const category = li.textContent.trim();
        const subItems = dropdownData[type][category] || [];
        const hasSelection = subItems.some(item => selectedOptions[type].includes(item));
        
        if (hasSelection) {
            li.classList.add('has-selections');
        } else {
            li.classList.remove('has-selections');
        }
    });
}

/**
 * Formaterar valen och skriver in dem i de dolda input-fälten inför POST till backend.
 * Uppdaterar även dropdown-knappens text för att spegla antalet val.
 */
function updateButtonAndInput(type) {
    // 🔥 LÄGG TILL DETTA: Om vi är på en sida utan sökknappar (t.ex. profilsidan), avbryt!
    const btnId = `${type}-btn`;
    if (!document.getElementById(btnId)) return; 
    
    const inputId = type === 'ort' ? 'location-input' : 'keyword-input';
    
    let finalValuesToBackend = [];

    // Om alla underkategorier är valda, skicka Huvudkategorins namn till API:et för effektivare sökning.
    if (type === 'yrke') {
        for (const [mainCategory, subItems] of Object.entries(dropdownData.yrke)) {
            const hasSelectedSubItems = subItems.some(item => selectedOptions.yrke.includes(item));
            if (hasSelectedSubItems) {
                finalValuesToBackend.push(mainCategory);
            }
        }
    } else if (type === 'ort') {
        for (const [mainCategory, subItems] of Object.entries(dropdownData.ort)) {
            const selectedInThisCategory = subItems.filter(item => selectedOptions.ort.includes(item));
            
            if (selectedInThisCategory.length === subItems.length && subItems.length > 0) {
                finalValuesToBackend.push(mainCategory);
            } else if (selectedInThisCategory.length > 0) {
                finalValuesToBackend.push(...selectedInThisCategory);
            }
        }
    }
    
    document.getElementById(inputId).value = finalValuesToBackend.join("|");
    
    // Uppdatera knapptext
    let btnText = type === 'ort' ? 'Ort: ' : 'Yrke: ';
    if (selectedOptions[type].length === 0) {
        btnText += 'Alla';
    } else if (selectedOptions[type].length === 1) {
        btnText += selectedOptions[type]; 
    } else {
        btnText += `${selectedOptions[type].length} valda`; 
    }
    
    document.getElementById(btnId).innerHTML = `${btnText} <span class="arrow">▼</span>`;
    updateCategoryIndicators(type);
}

/**
 * Rensar alla gjorda val inom en specifik kategori.
 */
function clearAll(type) {
    selectedOptions[type] = [];
    updateButtonAndInput(type);
    document.querySelectorAll(`#${type}-subitems input[type="checkbox"]`).forEach(box => box.checked = false);
}


/* ============================================================================
   3. DOM CONTENT LOADED (Återställning av State & UI-logik)
   ============================================================================ */

document.addEventListener('DOMContentLoaded', () => {
    
    // --- Återställ sparade sökval ---
    const sparadeVal = sessionStorage.getItem('jobBotSelections');
    if (sparadeVal) {
        selectedOptions = JSON.parse(sparadeVal);
        updateButtonAndInput('ort');
        updateButtonAndInput('yrke');
    }

    // --- Återställ formulärsdata ---
    const cvTextEl = document.querySelector('textarea[name="cv_text"]');
    if (cvTextEl && sessionStorage.getItem('cvText')) {
        cvTextEl.value = sessionStorage.getItem('cvText');
    }

    const limitEl = document.querySelector('input[name="limit"]');
    if (limitEl && sessionStorage.getItem('jobLimit')) {
        limitEl.value = sessionStorage.getItem('jobLimit'); 
    }

    const toneEl = document.querySelector('select[name="tone"]');
    if (toneEl && sessionStorage.getItem('jobTone')) {
        toneEl.value = sessionStorage.getItem('jobTone');
    }

    // --- Återställ senast hämtade sökresultat ---
    const resultsContainer = document.getElementById('results-container');
    if (resultsContainer) {
        if (resultsContainer.innerHTML.trim() !== "") {
            sessionStorage.setItem('savedResults', resultsContainer.innerHTML);
        } else {
            const savedResults = sessionStorage.getItem('savedResults');
            if (savedResults) {
                resultsContainer.innerHTML = savedResults;
            }
        }
    }

    // --- Logik för interaktiv filuppladdnings-UI ---
    document.querySelectorAll('.custom-file-upload').forEach(container => {
        const input = container.querySelector('input[type="file"]');
        const fileChosenSpan = container.querySelector('.file-chosen-text');

        if(input && fileChosenSpan) {
            input.addEventListener('change', function() {
                if (this.files && this.files.length > 0) {
                    if (this.files.length === 1) {
                        fileChosenSpan.textContent = this.files[0].name;                    
                    } else {
                        fileChosenSpan.textContent = `${this.files.length} filer valda`;
                    }
                    fileChosenSpan.style.color = '#222831';
                    fileChosenSpan.style.fontWeight = 'bold';
                    fileChosenSpan.style.fontStyle = 'normal';
                } else {
                    fileChosenSpan.textContent = this.multiple ? 'Inga filer valda' : 'Ingen fil vald';
                    fileChosenSpan.style.color = '#948979';
                    fileChosenSpan.style.fontWeight = 'normal';
                    fileChosenSpan.style.fontStyle = 'italic';
                }
            });
        }
    });
});


/* ============================================================================
   4. FORM SUBMIT & NAVIGATION LOGIC
   ============================================================================ */

const searchForm = document.querySelector('form[action="/"]'); 
if(searchForm) {
    searchForm.addEventListener('submit', function() {
        // Spara state i session storage inför sidomladdningen
        sessionStorage.setItem('jobBotSelections', JSON.stringify(selectedOptions));
        
        const cvTextEl = document.querySelector('textarea[name="cv_text"]');
        if(cvTextEl) sessionStorage.setItem('cvText', cvTextEl.value);
        
        const limitEl = document.querySelector('input[name="limit"]');
        if(limitEl) sessionStorage.setItem('jobLimit', limitEl.value);
        
        const toneEl = document.querySelector('select[name="tone"]');
        if(toneEl) sessionStorage.setItem('jobTone', toneEl.value);
        
        // Applicera animation för att visa att backend processar förfrågan
        const btn = document.querySelector('.submit-btn');
        if(btn) {
            btn.innerHTML = 'Söker jobb och genererar brev... ⏳<br><small style="font-size: 14px; font-weight: normal;">(Detta kan ta upp till en minut beroende på vald gräns)</small>';
            btn.style.backgroundColor = '#52796F';
            btn.style.pointerEvents = 'none';
        }
    });
}

// Förhindra re-submission av formuläret om användaren uppdaterar (F5) sidan
if (window.history.replaceState) {
    window.history.replaceState(null, null, window.location.href);
}