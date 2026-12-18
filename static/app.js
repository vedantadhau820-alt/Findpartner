/* FindPartner: small helpers. Plain JS, no libraries. */
(function () {
  'use strict';

  async function api(url, method, body) {
    const res = await fetch(url, {
      method: method || 'POST', credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': document.querySelector('meta[name=csrf-token]').content },
      body: body === undefined ? undefined : JSON.stringify(body)
    });
    let data = {};
    try { data = await res.json(); } catch (e) { /* no body */ }
    if (!res.ok) throw new Error(data.error || 'Something went wrong. Try again.');
    return data;
  }

  function showError(scope, msg) {
    const el = scope.querySelector('[data-error]');
    if (el) el.textContent = msg; else alert(msg);
  }

  function safeNext(fallback) {
    const n = new URLSearchParams(location.search).get('next');
    try { const url = new URL(n, location.origin); return n && n.startsWith('/') && url.origin === location.origin ? url.pathname + url.search : fallback; } catch (_) { return fallback; }
  }

  const signup = document.querySelector('form[data-api="/api/signup"]');
  if (signup) {
    const {email, password, confirm_password: repeat, name: fullName} = signup.elements;
    password.setAttribute('aria-describedby', 'pw-help');
    function validate() {
      const [local, domain, extra] = email.value.split('@');
      const labels = (domain || '').split('.');
      const valid = extra === undefined && local.length > 0 && local.length <= 64 &&
        !local.startsWith('.') && !local.endsWith('.') && !local.includes('..') &&
        labels.length > 1 && /^[a-z]{2,63}$/i.test(labels.at(-1)) &&
        labels.every(v => /^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$/i.test(v));
      email.setCustomValidity(email.value && !valid ? 'Enter an email like name@example.com.' : '');
      fullName.setCustomValidity(fullName.value && !/\p{L}/u.test(fullName.value) ? 'Include letters in your name.' : '');
      const pw = password.value;
      let issue = '';
      if (/[\s\p{C}]/u.test(pw)) issue = 'Remove spaces and hidden characters.';
      else if (pw && (Array.from(pw).length < 8 || !/\p{L}/u.test(pw) || !/[0-9]/.test(pw) || !/[^\p{L}\p{N}\s]/u.test(pw)))
        issue = 'Use 8–128 characters including a letter, digit and special character.';
      password.setCustomValidity(issue);
      repeat.setCustomValidity(repeat.value && repeat.value !== pw ? 'Passwords do not match.' : '');
    }
    signup.addEventListener('input', validate);
    signup.addEventListener('change', validate);
    signup.addEventListener('submit', e => {
      validate();
      if (!signup.reportValidity()) { e.preventDefault(); e.stopImmediatePropagation(); }
    }, true);
  }

  /* ---- generic forms: <form data-api="/api/..." data-next="/page/{id}"> ---- */
  document.querySelectorAll('form[data-api]').forEach(function (form) {
    form.addEventListener('submit', async function (e) {
      e.preventDefault();
      showError(form, '');
      const submit = form.querySelector('button[type=submit]');
      if (submit) { submit.disabled = true; submit.dataset.oldText = submit.textContent; submit.textContent = 'Please wait…'; }
      const body = {};
      if (form.dataset.api === '/api/listings' && form.querySelector('#place-rows')) {
        body.places = Array.from(form.querySelectorAll('.place-row')).map(function (row) {
          return { kind: row.querySelector('.place-kind').value, name: row.querySelector('.place-name').value.trim(), distance_m: parseInt(row.querySelector('.place-distance').value, 10) };
        }).filter(function (p) { return p.name || Number.isFinite(p.distance_m); });
      }
      Array.from(form.elements).forEach(function (el) {
        if (!el.name || el.type === 'file') return;
        if (el.type === 'checkbox') { body[el.name] = el.checked; return; }
        const v = el.type === 'password' ? el.value : el.value.trim();
        if (v === '') return;
        const t = el.dataset.type;
        if (t === 'int') body[el.name] = Number(v);
        else if (t === 'float') body[el.name] = Number(v);
        else if (t === 'emails') body[el.name] = v.split(/[\s,;]+/).filter(Boolean);
        else if (t === 'places') {
          body[el.name] = v.split('\n').map(function (line) {
            const p = line.split('|').map(function (s) { return s.trim(); });
            return { kind: (p[0] || '').toLowerCase(), name: p[1] || p[0], distance_m: parseInt(p[2], 10) };
          }).filter(function (p) { return p.name && p.distance_m >= 0; });
        } else body[el.name] = v;
      });
      if (form.dataset.api === '/api/listings') {
        body.amenities = {};
        form.querySelectorAll('[data-amenity]').forEach(function (el) { body.amenities[el.dataset.amenity] = el.checked; });
      }
      if (form.dataset.api === '/api/flats') {
        body.emails = Array.from(form.querySelectorAll('.member-email')).map(el => el.value.trim()).filter(Boolean);
      }
      try {
        let data;
        const photo = form.querySelector('input[name="photo"]');
        if (form.dataset.api === '/api/listings' && photo && photo.files.length) {
          const formData = new FormData();
          formData.append('listing', JSON.stringify(body)); formData.append('photo', photo.files[0]);
          const result = await fetch(form.dataset.api, {method:'POST', body:formData, credentials:'same-origin',
            headers:{'X-CSRF-Token':document.querySelector('meta[name=csrf-token]').content}});
          data = await result.json();
          if (!result.ok) throw new Error(data.error || 'Could not create listing.');
        } else data = await api(form.dataset.api, form.dataset.method || 'POST', body);
        const next = form.dataset.next;
        if (form.dataset.api === '/api/signup' || form.dataset.api === '/api/login') {
          location.href = data.quiz_completed ? safeNext('/') : '/quiz';
        } else if (next === '/dashboard' && location.search.includes('next=')) location.href = safeNext('/dashboard');
        else if (next) location.href = next.replace('{id}', data.id);
        else location.reload();
      } catch (err) { showError(form, err.message); }
      finally { if (submit) { submit.disabled = false; submit.textContent = submit.dataset.oldText; } }
    });
  });

  const filterMobile = document.getElementById('filter-mobile');
  const discoveryFilters = document.getElementById('discovery-filters');
  if (filterMobile && discoveryFilters) {
    discoveryFilters.classList.add('can-collapse');
    filterMobile.addEventListener('click', () => {
      const open = discoveryFilters.classList.toggle('filters-open');
      filterMobile.setAttribute('aria-expanded', String(open));
    });
  }

  /* ---- quiz: one question per screen ---- */
  const quiz = document.getElementById('quiz');
  if (quiz) {
    const steps = Array.from(quiz.querySelectorAll('.quiz-step'));
    const progress = document.getElementById('quiz-progress');
    const next = document.getElementById('quiz-next');
    const back = document.getElementById('quiz-back');
    let i = 0;
    function render() {
      steps.forEach(function (s, n) { s.hidden = n !== i; });
      back.style.visibility = i === 0 ? 'hidden' : 'visible';
      if (progress) progress.style.width = ((i + 1) / steps.length * 100) + '%';
      next.textContent = i === steps.length - 1 ? 'See my matches' : 'Next';
      showError(quiz, '');
    }
    back.addEventListener('click', function () { if (i > 0) { i--; render(); } });
    next.addEventListener('click', async function () {
      if (!steps[i].querySelector('input:checked')) { showError(quiz, 'Select an answer to continue.'); return; }
      if (i < steps.length - 1) { i++; render(); return; }
      const answers = {};
      steps.forEach(function (s) { answers[s.dataset.key] = parseInt(s.querySelector('input:checked').value, 10); });
      try { next.disabled = true; await api('/api/quiz', 'PUT', { answers: answers }); location.href = '/'; }
      catch (err) { showError(quiz, err.message); next.disabled = false; }
    });
    render();
  }

  /* ---- agreement ---- */
  const agForm = document.getElementById('agreement-form');
  if (agForm) {
    agForm.addEventListener('submit', async function (e) {
      e.preventDefault();
      const clauses = Array.from(agForm.querySelectorAll('input[data-before]')).map(function (inp) {
        return { before: inp.dataset.before, value: inp.value.trim() || '___', after: inp.dataset.after };
      });
      try { await api(agForm.dataset.url, 'POST', { clauses: clauses }); location.reload(); }
      catch (err) { showError(agForm, err.message); }
    });
  }
  document.querySelectorAll('[data-sign]').forEach(function (btn) {
    btn.addEventListener('click', async function () {
      try { await api(btn.dataset.sign, 'POST'); location.reload(); }
      catch (err) { showError(btn.parentElement, err.message); }
    });
  });


  /* ---- nearby places: add/remove simple rows ---- */
  const placeRows = document.getElementById('place-rows');
  const addPlace = document.getElementById('add-place');
  if (placeRows && addPlace) {
    placeRows.addEventListener('click', e => {
      if (e.target.classList.contains('place-remove')) {
        const row = e.target.closest('.place-row');
        if (placeRows.children.length > 1) row.remove();
        else {row.querySelector('.place-name').value=''; row.querySelector('.place-distance').value='';}
      }
    });
    addPlace.addEventListener('click', function () {
      if (placeRows.children.length >= 20) return;
      const row = placeRows.querySelector('.place-row').cloneNode(true);
      row.querySelector('.place-name').value = '';
      row.querySelector('.place-distance').value = '';
      if (!row.querySelector('.place-remove')) {
        const remove = document.createElement('button'); remove.type = 'button'; remove.className = 'place-remove'; remove.textContent = '×'; remove.setAttribute('aria-label', 'Remove place');
        row.appendChild(remove);
      }
      placeRows.appendChild(row);
    });
  }

  /* ---- payment due reminders: optional browser notification ---- */
  const reminder = document.querySelector('.reminder-banner');
  const enableReminder = document.getElementById('enable-reminders');
  if (enableReminder && 'Notification' in window) {
    enableReminder.addEventListener('click', async function () {
      const permission = await Notification.requestPermission();
      if (permission === 'granted' && reminder) new Notification('FindPartner: payment due tomorrow', { body: reminder.textContent.trim() });
      else enableReminder.textContent = 'Notifications not enabled';
    });
  }

  /* ---- map on the listing page ---- */
  window.addEventListener('DOMContentLoaded', function () {
  const mapEl = document.getElementById('map');
  if (mapEl && window.L) {
    const home = [parseFloat(mapEl.dataset.lat), parseFloat(mapEl.dataset.lng)];
    const map = L.map(mapEl, { scrollWheelZoom: false }).setView(home, 16);
    L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', { attribution: '<a href="https://www.openstreetmap.org/copyright">© OpenStreetMap contributors</a>'  }).addTo(map);
    function pin(ll, cls, label) {
      L.marker(ll, { title: label, icon: L.divIcon({ className: '', html: '<div class="pin-marker ' + cls + '"></div>', iconSize: [26, 26], iconAnchor: [13, 26] }) })
        .addTo(map).bindPopup(Object.assign(document.createElement('span'), {textContent: label}));
    }
    pin(home, 'pin-marker--home', 'This room');
    JSON.parse(mapEl.dataset.places || '[]').forEach(function (p) {
      if (p.lat !== null && p.lng !== null) pin([p.lat, p.lng], p.kind === 'pharmacy' || p.kind === 'hospital' ? 'pin-marker--med' : '', p.name + ', ' + p.distance_m + ' m');
    });
  } else if (mapEl) { mapEl.textContent = 'Map unavailable offline. Nearby facilities are listed below.'; }
  });
})();

document.addEventListener('DOMContentLoaded', function(){
 const list=document.getElementById('member-email-list'), add=document.getElementById('add-member-email');
 if(!list || !add)return;
 add.addEventListener('click',function(){
  const row=document.createElement('div');row.className='member-email-row';
  const input=document.createElement('input');input.type='email';input.className='member-email';input.placeholder='roommate@example.com';input.required=true;
  const remove=document.createElement('button');remove.type='button';remove.className='remove-email';remove.textContent='×';remove.setAttribute('aria-label','Remove email');
  row.append(input,remove);list.append(row);input.focus();
 });
 list.addEventListener('click',function(e){if(e.target.classList.contains('remove-email')){const rows=list.querySelectorAll('.member-email-row');if(rows.length>1)e.target.closest('.member-email-row').remove();else rows[0].querySelector('input').value='';}});
});
