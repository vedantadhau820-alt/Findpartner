(() => {
  'use strict';
  const byId = id => document.getElementById(id);
  const area = byId('area'), lat = byId('lat'), lng = byId('lng');
  const preview = byId('location-map'), link = byId('google-location');
  const options = byId('location-options'), select = byId('location-result');
  const status = byId('location-status'), find = byId('find-location');
  let map, marker, matches = [], revision = 0;
  function place(y, x) {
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
    preview.hidden = !valid || !window.L;
    if (!valid) { link.removeAttribute('href'); return; }
    const ll = [Number(lat.value),Number(lng.value)];
    link.href = 'https://www.google.com/maps/search/?api=1&query=' + encodeURIComponent(ll.join(','));
    if (!window.L) return;
    if (!map) {
      map = L.map(preview,{scrollWheelZoom:false});
      L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png',{
        maxZoom:19, attribution:'<a href="https://www.openstreetmap.org/copyright">© OpenStreetMap contributors</a>'
      }).addTo(map);
      marker = L.marker(ll,{draggable:true, title:'Adjust listing location',
        icon:L.divIcon({className:'listing-point',iconSize:[22,22],iconAnchor:[11,11]})}).addTo(map);
      function adjust(point) {
        const pos = point.wrap();
        place(pos.lat,pos.lng);
        status.textContent = 'Pin adjusted. Check the location before saving.';
      }
      map.on('click',event => adjust(event.latlng));
      marker.on('dragend',() => adjust(marker.getLatLng()));
    }
    map.invalidateSize(); marker.setLatLng(ll); map.setView(ll,map.getZoom() || 15);
  }
  function clear() {
    revision++; options.hidden = true;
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
    try {
      const response = await fetch('/api/listing-location',{method:'POST',
        headers:{'Content-Type':'application/json','X-CSRF-Token':document.querySelector('meta[name=csrf-token]').content},
        body: JSON.stringify({query})});
      const data = await response.json();
      if (current !== revision) return;
      if (!response.ok) {status.textContent = data.error;return;}
      matches = data.results;
      if (!matches.length) {status.textContent = 'No match. Try a nearby landmark and city or enter coordinates manually.';return;}
      select.replaceChildren(...matches.map((m,i) => new Option(m.label,String(i))));
      options.hidden = false; choose();
    } catch (_) {
      if (current === revision) status.textContent = 'Search unavailable. Enter coordinates manually.';
    } finally {find.disabled = false;}
  });
  render();
})();
