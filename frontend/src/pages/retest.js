import { api } from '../api/workspace.js';
import { empty, heading } from '../components/common/heading.js';
import { notice } from '../hooks/forms.js';
import { navigate } from '../router/routes.js';
import { escapeHtml as e, shortId, timeText } from '../utils/format.js';

const state = { runId: '', date: '', team: '', strips: null, items: null, pool: null, orderKey: '' };

const percent = value => Math.round(value * 100);
const probBar = value => {
  const pct = percent(value);
  return `<span class="prob"><i style="--amount:${pct}%"></i></span> ${pct}%`;
};

function itemTables(items) {
  const selected = items.filter(item => item.decision === 'selected');
  const rejected = items.filter(item => item.decision === 'rejected');
  const row = item => `<tr><td>${e(item.sample_id)}</td><td>${e(item.condition)}</td>
    <td>${item.booth ? `${e(item.booth)}<br>${e(item.starts)}–${e(item.ends)}` : '—'}</td>
    <td>${probBar(item.p_over)}</td><td>${e(item.reason)}</td></tr>`;
  return `${selected.length ? `<h3>入选 ${selected.length} 张</h3>
    <div class="table-scroll"><table><thead><tr><th>试纸</th><th>工况</th><th>相亭 · 时段</th><th>超35秒概率</th><th>排入原因</th></tr></thead>
    <tbody>${selected.map(row).join('')}</tbody></table></div>` : ''}
    ${rejected.length ? `<h3>落选 ${rejected.length} 张</h3>
    <div class="table-scroll"><table><thead><tr><th>试纸</th><th>工况</th><th>相亭 · 时段</th><th>超35秒概率</th><th>落选原因</th></tr></thead>
    <tbody>${rejected.map(row).join('')}</tbody></table></div>` : ''}
    ${items.length ? '' : '<p class="muted">尚未排班。</p>'}`;
}

function slotGrid(board, canBook) {
  const times = [...new Set(board.slots.map(slot => slot.starts))].sort();
  const ends = Object.fromEntries(board.slots.map(slot => [slot.starts, slot.ends]));
  const byCell = new Map(board.slots.map(slot => [slot.booth + '|' + slot.starts, slot]));
  const cell = slot => {
    if (!slot) return '<td></td>';
    if (slot.sample_id) {
      return `<td><span class="slot s-booked" title="${e(slot.team)} 已约">${e(slot.sample_id)}</span></td>`;
    }
    if (!canBook) {
      return `<td><span class="slot ${slot.is_open ? 's-open' : 's-closed'}">${slot.is_open ? '空档' : '占用'}</span></td>`;
    }
    return `<td><button type="button" class="slot ${slot.is_open ? 's-open' : 's-closed'}"
      data-slot="${e(slot.id)}" data-next="${slot.is_open ? '0' : '1'}"
      title="点按${slot.is_open ? '关闭' : '打开'}空档">${slot.is_open ? '空档' : '占用'}</button></td>`;
  };
  return `<div class="table-scroll slots-scroll"><table class="slots-grid">
    <thead><tr><th scope="col">相亭</th>${times.map(starts => `<th scope="col">${e(starts)}–${e(ends[starts])}</th>`).join('')}</tr></thead>
    <tbody>${board.booths.map(booth => `<tr><th scope="row">${e(booth.code)}</th>
      ${times.map(starts => cell(byCell.get(booth.code + '|' + starts))).join('')}</tr>`).join('')}</tbody>
  </table></div>`;
}

export async function retestPage(profile, account, id) {
  const runs = (await api.runs()).filter(run => run.status === 'succeeded');
  if (!runs.length) {
    return {
      html: heading(profile.labels.retest, profile.retest.tagline) +
        empty('还没有已完成的计算单', '先在干燥配方试算页提交计算，成功后再安排返测。', '<a href="#runs">去提交计算</a>'),
    };
  }
  const run = runs.find(item => item.id === id) || runs[0];
  if (state.runId !== run.id) {
    Object.assign(state, { runId: run.id, date: '', strips: null, items: null, pool: null, orderKey: '' });
  }
  const detail = await api.run(run.id);
  if (!state.date) state.date = detail.result.rows.map(row => row.trial_date).sort().at(-1);
  if (!state.team) state.team = profile.retest.teams[0];
  const [board, orders, plan] = await Promise.all([
    api.booths(state.date),
    api.orders(state.date),
    api.plan({
      run_id: run.id, slot_date: state.date,
      strips: state.strips?.map(({ sample_id, condition, booths }) => ({ sample_id, condition, booths })) ?? null,
    }),
  ]);
  Object.assign(state, { strips: plan.strips, items: plan.items, pool: plan.pool });
  const canBook = account.role !== 'viewer';
  const boothCodes = board.booths.map(booth => booth.code);
  const stripRows = state.strips.map((strip, index) => `<tr>
    <td>${e(strip.sample_id)}</td><td>${e(strip.recommended_s ?? '—')}</td>
    <td>${probBar(strip.p_over)}</td>
    <td><input class="cond-input" data-cond="${index}" value="${e(strip.condition)}" maxlength="30" aria-label="${e(strip.sample_id)} 工况"></td>
    <td><details class="booth-pick"><summary>${strip.booths.length}/${boothCodes.length} 亭可去</summary>
      <div class="booth-grid">${boothCodes.map(code => `<label><input type="checkbox" data-strip="${index}"
        value="${e(code)}" ${strip.booths.includes(code) ? 'checked' : ''}>${e(code)}</label>`).join('')}</div>
    </details></td></tr>`).join('');
  const orderList = orders.map(order => `<details class="order">
    <summary><strong>${e(order.team)}</strong> · 入选 ${order.selected} / 落选 ${order.rejected} ·
      ${e(timeText(order.created_at))} · ${e(order.actor)} · 预约 ${e(shortId(order.key))}</summary>
    ${itemTables(order.items)}</details>`).join('');
  return {
    html: heading(profile.labels.retest, profile.retest.tagline) +
      `<div class="board"><aside class="side"><h2>排班设置</h2>
      <label>计算单<select id="retest-run">${runs.map(item =>
        `<option value="${item.id}" ${item.id === run.id ? 'selected' : ''}>${e(item.label)} · ${e(shortId(item.id))}</option>`).join('')}</select></label>
      <label>排班日期<input type="date" id="retest-date" value="${e(state.date)}"></label>
      <label>班组<select id="retest-team">${profile.retest.teams.map(team =>
        `<option ${team === state.team ? 'selected' : ''}>${e(team)}</option>`).join('')}</select></label>
      <h2 class="side-sub">各亭空档</h2>
      <p class="muted">${e(state.date)} · 剩余空档 ${state.pool.open}/${state.pool.total}，点按可打开或关闭。</p>
      ${slotGrid(board, canBook)}
      </aside><section class="work">
      <div class="work-head"><div><h2>待试纸与超时概率</h2>
      <p class="muted">按训练日期成组重采样 ${profile.retest.rounds} 次估计超 ${profile.retest.cycle_limit_s} 秒概率；先排最多试纸，同工况至多一张。</p></div>
      <div class="plan-actions"><button type="button" class="quiet" id="preview-plan">预览排班</button>
      ${canBook ? '<button type="button" id="confirm-plan">确认预约</button>' : ''}</div></div>
      <div class="table-scroll"><table><thead><tr><th>试纸</th><th>建议试机（秒）</th><th>超${profile.retest.cycle_limit_s}秒概率</th><th>工况</th><th>可去相亭</th></tr></thead>
      <tbody>${stripRows}</tbody></table></div>
      <div id="plan-result">${state.items ? itemTables(state.items) : ''}</div>
      <h2>当日已排定预约</h2>
      ${orderList || '<p class="muted">当日还没有预约。</p>'}
      <details class="details"><summary>排班口径</summary><p>${e(profile.retest.method)}</p></details>
      </section></div>`,
    mount(root, refresh) {
      root.querySelector('#retest-run').onchange = event => navigate('retest', event.target.value);
      root.querySelector('#retest-date').onchange = event => {
        Object.assign(state, { date: event.target.value, strips: null, items: null, orderKey: '' });
        refresh();
      };
      root.querySelector('#retest-team').onchange = event => { state.team = event.target.value; };
      for (const input of root.querySelectorAll('[data-cond]')) {
        input.addEventListener('input', () => { state.strips[Number(input.dataset.cond)].condition = input.value.trim(); });
      }
      for (const box of root.querySelectorAll('[data-strip]')) {
        box.addEventListener('change', () => {
          const strip = state.strips[Number(box.dataset.strip)];
          strip.booths = box.checked ? [...strip.booths, box.value] : strip.booths.filter(code => code !== box.value);
          box.closest('details').querySelector('summary').textContent = `${strip.booths.length}/${boothCodes.length} 亭可去`;
        });
      }
      for (const button of root.querySelectorAll('[data-slot]')) {
        button.addEventListener('click', async () => {
          button.disabled = true;
          try {
            await api.toggleSlot(button.dataset.slot, button.dataset.next === '1');
            refresh();
          } catch (error) {
            notice(error.message, 'error');
            button.disabled = false;
          }
        });
      }
      const serialize = () => state.strips.map(({ sample_id, condition, booths }) => ({ sample_id, condition, booths }));
      root.querySelector('#preview-plan').onclick = async event => {
        event.target.disabled = true;
        try {
          const plan = await api.plan({ run_id: run.id, slot_date: state.date, strips: serialize() });
          Object.assign(state, { strips: plan.strips, items: plan.items, pool: plan.pool });
          root.querySelector('#plan-result').innerHTML = itemTables(plan.items);
          notice('已按当前空档重新排班。');
        } catch (error) {
          notice(error.message, 'error');
        } finally {
          event.target.disabled = false;
        }
      };
      const confirmButton = root.querySelector('#confirm-plan');
      if (confirmButton) confirmButton.onclick = async () => {
        confirmButton.disabled = true;
        state.orderKey ||= crypto.randomUUID();
        try {
          const order = await api.book({
            key: state.orderKey, run_id: run.id, slot_date: state.date, team: state.team, strips: serialize(),
          });
          Object.assign(state, { orderKey: '', strips: null, items: null });
          notice(order.replayed ? '该预约此前已生效，重试未重复占位。'
            : `预约已生效：入选 ${order.selected} 张，落选 ${order.rejected} 张。`);
          refresh();
        } catch (error) {
          notice(`${error.message} 可重试，同一预约不会重复占位。`, 'error');
          confirmButton.disabled = false;
        }
      };
    },
  };
}
