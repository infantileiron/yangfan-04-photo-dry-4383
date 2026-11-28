import { request } from './client.js';

export const api = {
  signIn: data => request('/auth/login', { method: 'POST', body: data }),
  profile: () => request('/profile'),
  datasets: () => request('/datasets'),
  dataset: id => request('/datasets/' + id),
  upload: data => request('/datasets', { method: 'POST', body: data }),
  runs: () => request('/runs'),
  run: id => request('/runs/' + id),
  submit: data => request('/runs', { method: 'POST', body: data }),
  review: (id, data) => request('/runs/' + id + '/review', { method: 'POST', body: data }),
  reviews: () => request('/reviews'),
  audit: () => request('/audit'),
  booths: date => request('/retest/booths?date=' + date),
  plan: data => request('/retest/plan', { method: 'POST', body: data }),
  book: data => request('/retest/orders', { method: 'POST', body: data }),
  orders: date => request('/retest/orders?date=' + date),
  toggleSlot: (id, is_open) => request('/retest/slots/' + id, { method: 'POST', body: { is_open } }),
  download: path => request(path, { download: true }),
};
