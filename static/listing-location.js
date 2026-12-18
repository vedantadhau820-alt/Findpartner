(() => {
  'use strict';
  const byId = id => document.getElementById(id);
  const area = byId('area'), lat = byId('lat'), lng = byId('lng');
  const preview = byId('location-map'), link = byId('google-location');
  const options = byId('location-options'), select = byId('location-result');
  const status = byId('location-status'), find = byId('find-location');
  let map, marker, matches = [], revision = 0;
  const addressLink = byId('address-search');
  const pair = byId('coordinate-pair');
  function addressSearch() {
    const q = area.value.trim();
    addressLink.hidden = q.length < 3;
    if (addressLink.hidden) addressLink.removeAttribute('href');
    else addressLink.href = 'https://www.google.com/maps/search/?api=1&query=' + encodeURIComponent(q);
  }
  function place(y, x) {
    revision++;
    lat.value = y.toFixed(6);
    lng.value = x.toFixed(6);
    render();
  }
  function render() {
    lat.setCustomValidity(''); lng.setCustomValidity('');
    if (Boolean(lat.value) !== Boolean(lng.value)) {
      (lat.value ? lng : lat).setCustomValidity('Enter both coordinates or clear the pin.');
    }
    const valid = lat.value && lng.value && lat.validity.valid && lng.validity.valid;
    link.hidden = !valid;
    if (!valid) {
      link.removeAttribute('href');
      if (marker) marker.remove();
      preview.hidden = true;
      return;
    }
    const ll = [Number(lat.value),Number(lng.value)];
    link.href = 'https://www.google.com/maps/search/?api=1&query=' + encodeURIComponent(ll.join(','));
    showMap(ll);
  }
  function adjust(point) {
    const pos = point.wrap();
    place(pos.lat,pos.lng);
    status.textContent = 'Pin adjusted. Check the location before saving.';
  }
  function showMap(ll) {
    if (!window.L) return;
    preview.hidden = false;
    if (!map) {
      map = L.map(preview,{scrollWheelZoom:false});
      L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png',{
        maxZoom:19, attribution:'<a href="https://www.openstreetmap.org/copyright">© OpenStreetMap contributors</a>'
      }).addTo(map);
      map.on('click',event => adjust(event.latlng));
    }
    map.invalidateSize();
    if (!ll) {
      // A regional overview is only a starting view. Never submit its centre.
      if (!map.getCenter || !map.getZoom()) map.setView([22,79],4);
      return;
    }
    if (!marker) {
      marker = L.marker(ll,{draggable:true, title:'Adjust listing location',
        icon:L.divIcon({className:'listing-point',iconSize:[22,22],iconAnchor:[11,11]})});
      marker.on('dragend',() => adjust(marker.getLatLng()));
    }
    marker.setLatLng(ll).addTo(map);
    map.setView(ll,Math.max(map.getZoom() || 0,15));
  }
  function fallback(message) {
    status.textContent = message + (window.L ? ' Zoom in and tap the map to fill both coordinates.' : ' Paste a coordinate pair below.');
    showMap(null);
  }
  byId('pick-location').addEventListener('click', () => {
    revision++;
    fallback('Choose a nearby public landmark.');
  });
  byId('apply-pair').addEventListener('click', () => {
    const parts = pair.value.split(',').map(s => s.trim());
    const [y,x] = parts.map(Number);
    if (parts.length !== 2 || !parts.every(s => /^[-+]?\d+(?:\.\d+)?$/.test(s)) ||
        Math.abs(y)>90 || Math.abs(x)>180) {
      status.textContent = 'Use two valid numbers in latitude, longitude order.';
      return;
    }
    place(y,x); pair.value = ''; options.hidden = true;
    status.textContent = 'Coordinates applied. Check the pin before saving.';
  });
  addressSearch();
  function clear() {
    revision++; options.hidden = true; pair.value = ''; addressSearch();
    lat.value = ''; lng.value = ''; status.textContent = ''; render();
  }
  area.addEventListener('input', () => {
    const hadPin = lat.value || lng.value;
    clear();
    if (hadPin) status.textContent = 'Address changed. Find the new location before saving.';
  });
  byId('clear-location').addEventListener('click',clear);
  [lat,lng].forEach(field => field.addEventListener('input',() => {
    revision++; status.textContent = ''; render();
  }));
  function choose() {
    const result = matches[Number(select.value)];
    if (!result) return;
    place(result.lat,result.lng);
    status.textContent = 'Check the selected pin before saving.';
  }
  select.addEventListener('change',choose);
  find.addEventListener('click',async () => {
    const query = area.value.trim();
    if (query.length < 3) { status.textContent = 'Enter an area or landmark and city first.'; area.focus(); return; }
    const current = ++revision;
    options.hidden = true; find.disabled = true; status.textContent = 'Looking up location…';
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 21000);
    try {
      const response = await fetch('/api/listing-location',{method:'POST',signal:controller.signal,
        headers:{'Content-Type':'application/json','X-CSRF-Token':document.querySelector('meta[name=csrf-token]').content},
        body: JSON.stringify({query})});
      const data = await response.json().catch(() => null);
      if (current !== revision) return;
      if (response.status === 401 || response.status === 403) {
        status.textContent = 'Session expired. Refresh and sign in again.'; return;
      }
      if (!response.ok || !Array.isArray(data?.results)) {
        fallback(data?.error || 'Search request failed (HTTP ' + response.status + ').'); return;
      }
      matches = data.results;
      if (!matches.length) {fallback('No match. Try a nearby landmark and city.');return;}
      select.replaceChildren(...matches.map((m,i) => new Option(m.label,String(i))));
      options.hidden = false; choose();
    } catch (_) {
      if (current === revision) fallback(controller.signal.aborted ? 'Search timed out.' : 'Could not reach the search endpoint.');
    } finally {clearTimeout(timer); find.disabled = false;}
  });
  render();
})();
