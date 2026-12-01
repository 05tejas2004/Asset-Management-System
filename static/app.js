'use strict';
document.addEventListener('DOMContentLoaded',()=>{
  const toggle=document.querySelector('#menu-toggle');
  const sidebar=document.querySelector('.sidebar');
  if(toggle&&sidebar) toggle.addEventListener('click',()=>sidebar.classList.toggle('open'));
  for(const control of document.querySelectorAll('[data-confirm]')){
    control.addEventListener('click',(e)=>{
      if(!window.confirm(control.getAttribute('data-confirm'))) e.preventDefault();
    });
  }
  for(const control of document.querySelectorAll('[data-print]')){
    control.addEventListener('click',()=>window.print());
  }
});

/* V10: local search on every rendered data table.
   This is an additional current-page filter; existing server-side filters remain authoritative. */
document.addEventListener('DOMContentLoaded', () => {
  document.querySelectorAll('.table-wrap table').forEach((table, index) => {
    const head = table.querySelector('thead');
    const tbody = table.querySelector('tbody');
    if (!head || !tbody || !tbody.rows.length) return;
    const wrap = table.closest('.table-wrap');
    if (!wrap) return;
    const headings = Array.from(head.querySelectorAll('th'));
    if (!headings.length || wrap.previousElementSibling?.classList.contains('dscl-search-toolbar')) return;
    const toolbar = document.createElement('div');
    toolbar.className = 'dscl-search-toolbar';
    const query = document.createElement('input');
    query.type = 'search';
    query.placeholder = 'Search this table...';
    query.setAttribute('aria-label', 'Search visible records in table ' + (index + 1));
    const column = document.createElement('select');
    column.setAttribute('aria-label', 'Choose column to search');
    column.add(new Option('All columns', '-1'));
    headings.forEach((th, i) => column.add(new Option(th.textContent.trim() || ('Column ' + (i + 1)), String(i))));
    const clear = document.createElement('button');
    clear.type = 'button';
    clear.textContent = 'Reset';
    const summary = document.createElement('span');
    summary.setAttribute('aria-live', 'polite');
    toolbar.append(query, column, clear, summary);
    wrap.parentNode.insertBefore(toolbar, wrap);
    function update() {
      const term = query.value.trim().toLocaleLowerCase();
      const selected = Number(column.value);
      let visible = 0, total = 0;
      for (const row of tbody.rows) {
        if (row.cells.length === 1 && row.cells[0].colSpan > 1) continue;
        total++;
        const value = selected < 0 ? row.textContent : (row.cells[selected]?.textContent || '');
        const match = value.toLocaleLowerCase().includes(term);
        row.hidden = !match;
        row.style.display = match ? '' : 'none';
        if (match) visible++;
      }
      summary.textContent = visible + ' of ' + total + ' rows';
    }
    query.addEventListener('input', update);
    column.addEventListener('change', update);
    clear.addEventListener('click', () => { query.value = ''; column.value = '-1'; update(); });
    update();
  });
});
