'use strict';

const data = window.tenderSnapshot;
const byId = (id) => document.getElementById(id);
const period = byId('window-select');
const country = byId('country-select');
const category = byId('category-select');
const order = byId('sort-select');
const query = byId('query');
const dialog = byId('tender-dialog');
const download = byId('download');
const chart = byId('pipeline-chart');
const countryChart = byId('country-chart');
const all = 'all';
const drc = 'Democratic Republic of the Congo';
const stages = [
  { key: 'screened', label: 'screened' },
  { key: 'open', label: 'open' },
  { key: 'matches', label: 'matched' },
];
const csvFields = [
  'notice_id', 'title', 'notice_type', 'country', 'project_name', 'project_id', 'buyer', 'category',
  'publication_date', 'deadline_date', 'deadline_time_local', 'deadline_utc_offset', 'url',
  'bid_reference', 'matched_keywords', 'digest_status',
];
const dateFormat = new Intl.DateTimeFormat('en-GB', {day: 'numeric', month: 'short', year: 'numeric', timeZone: 'UTC'});
const normalized = (value) => value.normalize('NFD').replace(/\p{Mark}/gu, '').toLowerCase();
const dateLabel = (value) => value ? dateFormat.format(new Date(`${value}T00:00:00Z`)) : 'Not supplied';
const shortCountry = (name) => name === drc ? 'DRC' : name;
const formatOffset = (offset) => offset ? `UTC${offset.slice(0, 3)}:${offset.slice(3)}` : '';
const deadlineInstant = (row) => Date.parse(`${row.deadline_date}T${row.deadline_time_local || '23:59'}:00${row.deadline_utc_offset}`);
const grouped = (rows, key) => {
  const counts = new Map();
  for (const row of rows) counts.set(row[key], (counts.get(row[key]) || 0) + 1);
  return counts;
};
let visibleRows = [];

function element(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}

function addOption(select, value, label) {
  select.append(new Option(label, value));
}

function windowRows() {
  return period.value === all ? data.notices : data.notices.filter((row) => row.window === period.value);
}

function drawWindowChart() {
  const axis = element('div', undefined, 'axis');
  axis.setAttribute('aria-hidden', 'true');
  const plot = element('div', undefined, 'plot');
  const grid = element('div', undefined, 'gridlines');
  grid.setAttribute('aria-hidden', 'true');
  const step = 30;
  const max = Math.ceil(Math.max(...data.windows.map((item) => item.screened)) / step) * step;
  for (let value = 0; value <= max; value += step) {
    const tick = `${100 * value / max}%`;
    const label = element('span', value);
    label.style.setProperty('--tick', tick);
    axis.append(label);
    const rule = element('i');
    rule.style.setProperty('--tick', tick);
    grid.append(rule);
  }
  plot.append(grid);
  for (const item of data.windows) {
    const button = element('button', undefined, 'window-bar');
    button.type = 'button';
    button.dataset.window = item.id;
    const values = stages.map(({key, label}) => `${item[key]} ${label}`).join(', ');
    button.setAttribute('aria-label', `${item.label}: ${values}`);
    button.title = `${item.label}: ${values}`;
    const area = element('span', undefined, 'bar-area');
    area.setAttribute('aria-hidden', 'true');
    for (const {key} of stages) {
      const bar = element('span', undefined, `bar ${key}`);
      bar.style.setProperty('--height', `${139 * item[key] / max}px`);
      bar.append(element('span', item[key], 'bar-value'));
      area.append(bar);
    }
    button.append(area, element('span', item.label, 'window-caption'));
    button.addEventListener('click', () => {
      period.value = period.value === item.id ? all : item.id;
      refreshPeriod();
    });
    plot.append(button);
  }
  chart.replaceChildren(axis, plot);
}

function drawCountryChart(rows) {
  const counts = grouped(rows, 'country');
  const items = data.countries.map((name) => [name, counts.get(name) || 0]);
  items.sort(([nameA, a], [nameB, b]) => b - a || shortCountry(nameA).localeCompare(shortCountry(nameB)));
  const max = Math.max(1, ...items.map(([, value]) => value));
  const buttons = items.map(([name, count]) => {
    const button = element('button', undefined, 'country-row');
    button.type = 'button';
    button.dataset.country = name;
    button.setAttribute('aria-label', `${name}: ${count} ${count === 1 ? 'match' : 'matches'}`);
    const track = element('span', undefined, 'country-track');
    const fill = element('span', undefined, 'country-fill');
    fill.style.setProperty('--width', `${100 * count / max}%`);
    track.append(fill);
    button.append(element('span', shortCountry(name)), track, element('span', count, 'country-count'));
    button.addEventListener('click', () => {
      country.value = country.value === name ? all : name;
      refreshTable();
    });
    return button;
  });
  countryChart.replaceChildren(...buttons);
}

function refreshPeriod() {
  const windows = data.windows.filter((item) => period.value === all || period.value === item.id);
  const rows = windowRows();
  const totals = (key) => windows.reduce((sum, item) => sum + item[key], 0);
  byId('screened-value').textContent = totals('screened');
  byId('open-value').textContent = totals('open');
  byId('match-value').textContent = rows.length;
  const categories = grouped(rows, 'category');
  byId('match-description').textContent = rows.length
    ? [...categories].map(([name, count]) => `${name} (${count})`).join(' · ')
    : 'No data-related title matches';
  byId('country-value').replaceChildren(String(grouped(rows, 'country').size), element('span', ` / ${data.countries.length}`));
  for (const button of chart.querySelectorAll('[data-window]')) {
    button.setAttribute('aria-pressed', button.dataset.window === period.value);
  }
  drawCountryChart(rows);
  refreshTable(rows);
}

function openDetails(row) {
  byId('detail-id').textContent = `${row.notice_id} · ${row.country}`;
  byId('detail-title').textContent = row.title;
  const information = [
    ['Buyer', row.buyer], ['Category', row.category], ['Notice type', row.notice_type],
    ['Project', [row.project_name, row.project_id].filter(Boolean).join(' · ')],
    ['Bid reference', row.bid_reference], ['Published', dateLabel(row.publication_date)],
    ['Deadline', [dateLabel(row.deadline_date), row.deadline_time_local, formatOffset(row.deadline_utc_offset)].filter(Boolean).join(' · ')],
    ['Matched keywords', row.matched_keywords],
  ];
  const fields = information.map(([label, value]) => {
    const item = element('div');
    item.append(element('dt', label), element('dd', value || 'Not supplied'));
    return item;
  });
  byId('detail-fields').replaceChildren(...fields);
  byId('notice-link').href = row.url;
  dialog.showModal();
}

function makeRow(row) {
  const tr = element('tr');
  const title = element('td');
  const button = element('button', row.title, 'tender-link');
  button.type = 'button';
  button.addEventListener('click', () => openDetails(row));
  title.append(button, element('span', row.buyer || 'Buyer not supplied', 'buyer'));
  const kind = element('td');
  kind.append(element('span', row.category || 'Unspecified', row.category === 'Goods' ? 'category goods' : 'category'));
  const deadline = element('td', dateLabel(row.deadline_date));
  if (row.deadline_time_local) {
    deadline.append(element('span', `${row.deadline_time_local} ${formatOffset(row.deadline_utc_offset)}`.trim(), 'deadline-time'));
  }
  const location = element('td', shortCountry(row.country));
  if (row.country === drc) location.title = drc;
  tr.append(title, location, kind, deadline);
  return tr;
}

function refreshTable(rows = windowRows()) {
  const words = normalized(query.value.trim()).split(/\s+/).filter(Boolean);
  visibleRows = rows.filter((row) => {
    if (country.value !== all && row.country !== country.value) return false;
    if (category.value !== all && row.category !== category.value) return false;
    const content = normalized([row.title, row.buyer, row.notice_id, row.bid_reference, row.project_name, row.matched_keywords].join(' '));
    return words.every((word) => content.includes(word));
  });
  visibleRows.sort((a, b) => order.value === 'published'
    ? b.publication_date.localeCompare(a.publication_date) || a.notice_id.localeCompare(b.notice_id)
    : deadlineInstant(a) - deadlineInstant(b) || a.notice_id.localeCompare(b.notice_id));
  byId('tender-rows').replaceChildren(...visibleRows.map(makeRow));
  byId('result-status').textContent = `${visibleRows.length} of ${rows.length} ${rows.length === 1 ? 'opportunity' : 'opportunities'}`;
  byId('empty-state').hidden = visibleRows.length > 0;
  byId('table-scroll').hidden = visibleRows.length === 0;
  byId('empty-description').textContent = rows.length
    ? 'Try another country, category or search term.'
    : 'The selected window had no open notices matching the title keywords.';
  download.disabled = visibleRows.length === 0;
  for (const button of countryChart.querySelectorAll('[data-country]')) {
    button.setAttribute('aria-pressed', button.dataset.country === country.value);
  }
}

function downloadCsv() {
  const quoted = (value) => `"${String(value ?? '').replaceAll('"', '""')}"`;
  const lines = [csvFields.join(','), ...visibleRows.map((row) => csvFields.map((field) => quoted(row[field])).join(','))];
  const file = new Blob([`\ufeff${lines.join('\r\n')}\r\n`], {type: 'text/csv;charset=utf-8'});
  const objectUrl = URL.createObjectURL(file);
  const anchor = element('a');
  anchor.href = objectUrl;
  anchor.download = 'group7-tender-results.csv';
  document.body.append(anchor);
  anchor.click();
  anchor.remove();
  setTimeout(() => URL.revokeObjectURL(objectUrl), 1000);
}

for (const item of data.windows) addOption(period, item.id, `${item.label} 2026`);
for (const name of data.countries) addOption(country, name, name);
for (const name of [...new Set(data.notices.map((row) => row.category).filter(Boolean))].sort()) addOption(category, name, name);
period.addEventListener('change', refreshPeriod);
for (const control of [country, category, order, query]) control.addEventListener('input', () => refreshTable());
byId('reset').addEventListener('click', () => {
  period.value = country.value = category.value = all;
  order.value = 'deadline';
  query.value = '';
  refreshPeriod();
});
download.addEventListener('click', downloadCsv);
for (const link of document.querySelectorAll('nav a')) {
  link.addEventListener('click', () => {
    document.querySelector('nav [aria-current]')?.removeAttribute('aria-current');
    link.setAttribute('aria-current', 'location');
  });
}
drawWindowChart();
refreshPeriod();
