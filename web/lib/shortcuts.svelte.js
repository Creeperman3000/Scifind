import { tick } from 'svelte';
import { navigateTo, currentUrl, replaceUrl, ui, filterOpSymbol as opSymbol, overlays } from '$lib/core.svelte.js';
import { viewUrl, shell, filterState, tree } from '$lib/filters.svelte.js';
import { selection } from '$lib/selection.svelte.js';
import { print, openPrintDialog, printNow } from '$lib/print.svelte.js';
import { copyFormula } from '$lib/ui.js';

const SEQ_MS = 5000;
const MODIFIER_KEYS = { Shift: 1, Control: 1, Alt: 1, Meta: 1, AltGraph: 1, CapsLock: 1 };
const isModifierKey = (e) => !!(e && MODIFIER_KEYS[e.key]);
const NON_TEXT_INPUT_TYPES = [
	'hidden',
	'checkbox',
	'radio',
	'button',
	'submit',
	'reset',
	'file',
	'image'
];
function isEditable(el) {
	if (!el || !el.tagName) return false;
	const tag = el.tagName.toLowerCase();
	if (tag === 'textarea' || tag === 'select') return true;
	if (tag === 'input') {
		const type = (el.type || 'text').toLowerCase();
		return NON_TEXT_INPUT_TYPES.indexOf(type) === -1;
	}
	return !!el.isContentEditable;
}
const LIST_VIEWS = ['/formulas', '/quantities', '/search'];
const listPath = () => currentUrl().pathname;
const isListView = () => LIST_VIEWS.indexOf(listPath()) !== -1;
const isDetailView = () => /^\/(formula|quantity|constant|unit)\//.test(listPath());
const clampStep = (len, idx, dir) => Math.max(0, Math.min(len - 1, idx + dir));
const byId = (id) => document.getElementById(id);
const qsa = (sel, root) => Array.from((root || document).querySelectorAll(sel));
const vis = (sel, root) => qsa(sel, root).filter((el) => el.offsetParent !== null);
const reveal = (el) => (el?.scrollIntoView?.({ block: 'nearest' }), el);
function clickFirst(sel, onlyIfEnabled) {
	const el = sel[0] === '#' ? byId(sel.slice(1)) : document.querySelector(sel);
	if (!el || (onlyIfEnabled && el.classList.contains('disabled'))) return false;
	el.click(); return true;
}
function focusEl(el) {
	if (!el) return false;
	const tag = (el.tagName || '').toUpperCase();
	const focusable = ['INPUT', 'TEXTAREA', 'SELECT', 'BUTTON', 'A'].includes(tag);
	if (!el.hasAttribute('tabindex') && !focusable) el.setAttribute('tabindex', '-1');
	try {
		el.focus({ preventScroll: true });
	} catch {
		el.focus();
	}
	reveal(el);
	if (typeof el.select === 'function' && (tag === 'INPUT' || tag === 'TEXTAREA')) {
		try {
			el.select();
		} catch {}
	}
	return true;
}
function focusLink(el) {
	if (!el) return false;
	focusEl(el);
	setNavHighlight(el);
	return true;
}
function focusBody() {
	const ae = document.activeElement;
	if (ae && ae !== document.body && typeof ae.blur === 'function') ae.blur();
}
function printShortcut(e) {
	e?.preventDefault();
	if (print.open) {
		if (print.ready) printNow();
	} else {
		openPrintDialog();
	}
}
function ensureSidebar(side, fn) {
	if (shell.isOpen(side)) { fn(); return; }
	shell.toggleSidebar(side);
	requestAnimationFrame(() => requestAnimationFrame(fn));
}
function focusSearch() {
	if (document.querySelector('.topbar') && window.innerWidth < 768 && !shell.searchOpen) shell.enterSearch();
	focusEl(document.querySelector('.topbar-search input[name="q"]'));
}

/* ---- Result list + detail navigation ---- */
const LIST_LINK_SEL = '#main-content .formula-grid .formula-card a, #main-content tbody[data-list-container] a';
const listLinks = () => vis(LIST_LINK_SEL);
function moveListFocus(dir) {
	const links = listLinks();
	if (!links.length) return false;
	const idx = links.indexOf(document.activeElement);
	return focusLink(links[idx === -1 ? (dir > 0 ? 0 : links.length - 1) : (idx + dir + links.length) % links.length]);
}
function navContainers() {
	const p = listPath();
	if (p === '/quantities') return vis('#main-content tbody[data-list-container] tr');
	if (p === '/formulas') return vis('#main-content .formula-grid .formula-card');
	return null;
}
function gridCols(cards) {
	if (!cards.length) return 1;
	const top = cards[0].offsetTop;
	let n = 0;
	while (n < cards.length && Math.abs(cards[n].offsetTop - top) < 2) n++;
	return Math.max(1, n);
}
const navHighlightEl = () => document.querySelector('.kb-current');
const navContainer = (link) =>
	!link?.closest
		? null
		: link.closest('.formula-card') ||
			link.closest('tr') ||
			link.closest('.link-list li') ||
			link;
const clearNavHighlight = (root) =>
	qsa('.kb-current', root).forEach((el) => el.classList.remove('kb-current'));
function setNavHighlight(link) {
	clearNavHighlight();
	const c = navContainer(link);
	if (c) c.classList.add('kb-current');
}
function linkModeActive() {
	const cur = navHighlightEl(), ae = document.activeElement;
	return !!(cur && ae && ae !== document.body && ae.closest?.('a') && cur.contains(ae));
}
function demoteNavLink() { if (!linkModeActive()) return false; document.activeElement.blur(); return true; }
function gotoContainer(el) { if (!el) return false; focusBody(); setNavHighlight(el); reveal(el); return true; }
function leaveNav(toBottom) {
	clearNavHighlight(); focusBody();
	const scroller = byId('main-content'), y = toBottom && scroller ? scroller.scrollHeight : 0;
	if (scroller) {
		if (typeof scroller.scrollTo === 'function') { try { scroller.scrollTo(0, y); } catch { scroller.scrollTop = y; } }
		else scroller.scrollTop = y;
	}
	try { window.scrollTo(0, y); } catch {}
	return true;
}
function stepTo(list, idx, next, dir, axis) {
	if (axis !== 'horizontal' && idx !== -1 && next === idx) return leaveNav(dir > 0);
	return gotoContainer(list[next]);
}
function gridStep(list, idx, dir, axis, cols) {
	if (axis === 'vertical') return dir > 0 ? Math.min(list.length - 1, idx + cols) : Math.max(0, idx - cols);
	const col = idx % cols;
	if (dir < 0) return col > 0 ? idx - 1 : idx;
	return col < cols - 1 && idx + 1 < list.length ? idx + 1 : idx;
}
function moveContainer(dir, axis) {
	const list = navContainers();
	if (!list || !list.length) return listPath() === '/search' ? moveListFocus(dir) : false;
	const idx = list.indexOf(navHighlightEl());
	let next;
	if (idx === -1) next = dir > 0 ? 0 : list.length - 1;
	else if (listPath() === '/formulas') next = gridStep(list, idx, dir, axis, gridCols(list));
	else next = dir > 0 ? Math.min(list.length - 1, idx + 1) : Math.max(0, idx - 1);
	return stepTo(list, idx, next, dir, axis);
}

/* ---- Detail-page navigation ---- */
const DETAIL_SEL = '#main-content .detail-section :is(table tbody tr, .formula-grid .formula-card, .link-list li)';
const detailContainers = () => vis(DETAIL_SEL);
const detailFocusable = (c, sel) => (!c || !c.querySelector ? null : c.tagName === 'A' ? c : c.querySelector(sel));
function detailAllLinks() {
	const out = [];
	detailContainers().forEach((c) => vis('a', c).forEach((a) => out.push(a)));
	return out;
}
function stepLinks(links, dir, fromEl) {
	const li = links.indexOf(fromEl || document.activeElement);
	if (li !== -1 && li + dir >= 0 && li + dir < links.length) focusLink(links[li + dir]);
	else focusBody();
	return true;
}
function moveDetail(dir, axis) {
	const list = detailContainers();
	if (!list.length) return false;
	const idx = list.indexOf(navHighlightEl());
	if (idx === -1) return gotoContainer(list[dir > 0 ? 0 : list.length - 1]);
	const cur = list[idx], grid = cur.closest?.('.formula-grid');
	if (grid && cur.classList.contains('formula-card')) {
		const cards = vis('.formula-card', grid), pos = cards.indexOf(cur), cols = gridCols(cards);
		if (axis === 'vertical') {
			const v = pos + dir * cols;
			if (v >= 0 && v < cards.length) return gotoContainer(cards[v]);
		} else if (pos + dir >= 0 && pos + dir < cards.length && Math.abs(cards[pos + dir].offsetTop - cur.offsetTop) < 2) {
			return gotoContainer(cards[pos + dir]);
		}
		const edge = dir > 0 ? list.indexOf(cards[cards.length - 1]) + 1 : list.indexOf(cards[0]) - 1;
		if (edge >= 0 && edge < list.length) return gotoContainer(list[edge]);
		return axis === 'horizontal' ? true : leaveNav(dir > 0);
	}
	return stepTo(list, idx, clampStep(list.length, idx, dir), dir, axis);
}
function detailDrillOrNext() {
	const cur = navHighlightEl();
	if (!cur) return false;
	if (linkModeActive()) return stepLinks(detailAllLinks(), 1);
	const first = detailFocusable(cur, 'a, button:not([disabled])');
	return first ? focusLink(first) : moveDetail(1, 'horizontal');
}
function focusSiBaseUnit(toggleRow) {
	const table = toggleRow.closest?.('table');
	if (!table || !table.classList.contains('si-expanded')) return;
	const base = table.querySelector('tbody tr[data-exp="0"]') || table.querySelector('tbody tr:not(.si-toggle-row)');
	if (base && base.offsetParent !== null) gotoContainer(base);
}
function loadMore() {
	const btn = document.querySelector('[data-load-more-btn]');
	if (btn && btn.offsetParent !== null && !btn.dataset.loading) { btn.click(); return true; }
	return false;
}

/* ---- Filter targets ---- */
function toggleExplicitMode(name) {
	const url = new URL(currentUrl().href);
	if (url.searchParams.get(name) === 'or') url.searchParams.delete(name);
	else url.searchParams.set(name, 'or');
	const qs = url.searchParams.toString();
	navigateTo(url.pathname + (qs ? '?' + qs : ''));
}
const toggleDimMode = () => isListView() && toggleExplicitMode('dim_mode');
const toggleQtyMode = () => isListView() && toggleExplicitMode('qty_mode');
function modeToggleLabel(isDim) {
	const which = isDim ? 'dim' : 'qty';
	const or = currentUrl().searchParams.get(which + '_mode') === 'or';
	return ui('filter.' + which + '_mode_' + (or ? 'or' : 'and'), isDim ? 'Dimension AND/OR' : 'Quantity AND/OR');
}
function focusQtySearch() { ensureSidebar('left', () => { const inp = byId('qty-search'); if (inp) focusEl(inp); }); }
function handleFilterKey(k) {
	if (!isListView()) return true;
	const lk = (k || '').toLowerCase();
	if (k === 'q') focusQtySearch();
	else if (k === 'Q') toggleQtyMode();
	else if (k === 'd') ensureSidebar('left', () => enterDimMode());
	else if (k === 'D') toggleDimMode();
	else if (lk === 's') ensureSidebar('left', () => enterSortMode());
	else if (k === 'r') enterDiffMode(false);
	else if (k === 'R') enterDiffMode(true);
	else if (lk === 't') enterTreeMode();
	return true;
}

/* ---- Difficulty range ---- */
function diffDigitToVal(k) {
	if (!/^[0-9]$/.test(k || '')) return null;
	const n = parseInt(k, 10);
	return n === 0 ? 10 : n;
}
const enterDiffMode = (isMax) => { if (isListView()) setPending(isMax ? 'fR' : 'fr'); };
function setDiffBound(isMax, k) {
	if (!isListView()) return true;
	const v = diffDigitToVal(k);
	if (v === null) { setPending(isMax ? 'fR' : 'fr'); return true; }
	filterState.setDiffBound(isMax, v);
	return true;
}

/* ---- Dimension picker ---- */
const DIM_LETTERS = { m: 'M', l: 'L', t: 'T', i: 'I', n: 'N', j: 'J' };
const DIM_OPS = { l: 'leq', g: 'geq', e: 'eq' };
let pendingDimOp = null;
function dimRowLetters() {
	const taken = {}, out = [];
	qsa('.filter-dim-row').forEach((row) => {
		const sym = (row.getAttribute('data-dim') || '').toUpperCase();
		let letter = Object.keys(DIM_LETTERS).find((L) => DIM_LETTERS[L] === sym && !taken[L]) || null;
		if (letter) taken[letter] = true;
		else if (!taken.h) { letter = 'h'; taken.h = true; }
		out.push({ row, letter });
	});
	return out;
}
const dimGroupedOptions = () =>
	dimRowLetters().map((entry, i) => {
		const nameEl = entry.row.querySelector('.dim-name');
		const key = entry.letter ? entry.letter + '/' + (i + 1) : String(i + 1);
		const name =
			nameEl?.textContent.trim() || entry.row.getAttribute('data-dim') || '';
		return [key, name];
	});
function dimRowFor(k) {
	if (/^[1-9]$/.test(k)) return qsa('.filter-dim-row')[parseInt(k, 10) - 1] || null;
	let found = null;
	dimRowLetters().forEach((entry) => { if (entry.letter === k) found = found || entry.row; });
	return found;
}
function enterDimMode() { pendingDimOp = null; setPending('fd'); }
function handleDimKey(k, shifted, state) {
	if (state === 'fde') { setPending(DIM_OPS[k] ? ((pendingDimOp = DIM_OPS[k]), 'fdo') : 'fde'); return true; }
	if (k === 'f' || k === 'b') {
		pendingDimOp = null; clearPending();
		const btn = byId(k === 'f' ? 'dim-fill-zeros' : 'dim-base-qty');
		if (isListView() && btn && getComputedStyle(btn).pointerEvents !== 'none') btn.click();
		return true;
	}
	if (state === 'fd' && k === 'e' && !shifted) { setPending('fde'); return true; }
	const row = dimRowFor(k);
	if (!row) { setPending(state); return true; }
	const op = state === 'fdo' ? pendingDimOp : null;
	pendingDimOp = null;
	ensureSidebar('left', () => { if (op) setDimOperator(row, op); focusEl(row.querySelector('.dim-val') || row); });
	clearPending();
	return true;
}
function setDimOperator(row, op) {
	const val = row.querySelector('.dim-val'), d = row.getAttribute('data-dim');
	if (!d || !val) return false;
	filterState.setDimOp(d, op);
	if (val) focusEl(val);
	return true;
}

/* ---- Sort picker ---- */
const SORT_LETTERS = {
	r: 'relevance',
	q: 'qty',
	i: 'id',
	n: 'name',
	d: 'diff_asc',
	D: 'diff_desc',
	t: 'topic_tree',
	T: 'topic_alpha'
};
function sortLetterOptions() {
	const allowed = filterState.sort.available || [];
	const labels = ui('sort') || {};
	return Object.keys(SORT_LETTERS)
		.filter((L) => allowed.indexOf(SORT_LETTERS[L]) !== -1)
		.map((L) => [L, labels[SORT_LETTERS[L]] || SORT_LETTERS[L]]);
}
function enterSortMode() {
	clearPending();
	ensureSidebar('left', () => {
		clickFirst('#sort-trigger');
		setPending('fs');
	});
}
function handleSortKey(L) {
	const key = SORT_LETTERS[L], allowed = filterState.sort.available || [];
	if (!key || allowed.indexOf(key) === -1) enterSortMode();
	else { filterState.setSort(key); clearPending(); }
	return true;
}

/* ---- Topic-tree navigator ---- */
const treeApi = () => (tree.loaded ? tree : null);
const treeModeHl = () => shortcuts.treeHl;
const treeVisibleRows = () => vis('#science-tree .tree-row');
const treeRowById = (id) => treeVisibleRows().find((r) => r.getAttribute('data-id') === id) || null;
const treeRowDepth = (row) => parseInt(row.getAttribute('data-depth') || '0', 10) || 0;
function treeChildrenOf(row, rows) {
	rows = rows || treeVisibleRows();
	const out = [], depth = treeRowDepth(row);
	let started = false;
	for (let i = 0; i < rows.length; i++) {
		if (rows[i] === row) { started = true; continue; }
		if (!started) continue;
		if (treeRowDepth(rows[i]) <= depth) break;
		if (treeRowDepth(rows[i]) === depth + 1) out.push(rows[i]);
	}
	return out;
}
function treeSiblingsOf(row, rows) {
	rows = rows || treeVisibleRows();
	const depth = treeRowDepth(row);
	const idx = rows.indexOf(row);
	const out = [row];
	let i = idx;
	while (i - 1 >= 0 && treeRowDepth(rows[i - 1]) >= depth) {
		i--;
		if (treeRowDepth(rows[i]) === depth) out.unshift(rows[i]);
	}
	i = idx;
	while (i + 1 < rows.length && treeRowDepth(rows[i + 1]) >= depth) {
		i++;
		if (treeRowDepth(rows[i]) === depth) out.push(rows[i]);
	}
	return out;
}
function treeCandidates() {
	const rows = treeVisibleRows();
	if (!treeModeHl()) return rows.filter((r) => treeRowDepth(r) === 0);
	const hlRow = treeRowById(treeModeHl());
	if (!hlRow) return [];
	const kids = treeChildrenOf(hlRow, rows);
	return kids.length ? kids : treeSiblingsOf(hlRow, rows);
}
const clearHints = () => qsa('.kb-hint').forEach((el) => el.remove());
function badgeRow(row, text) {
	if (!row || row.querySelector('.kb-hint')) return;
	const badge = document.createElement('kbd');
	badge.className = 'kb-hint'; badge.textContent = text; row.appendChild(badge);
}
function refreshTreeHints() {
	clearHints();
	clearNavHighlight(byId('science-tree'));
	const hlRow = treeModeHl() ? treeRowById(treeModeHl()) : null;
	if (hlRow) hlRow.classList.add('kb-current');
	treeCandidates().slice(0, 9).forEach((row, i) => badgeRow(row, String(i + 1)));
}
function enterTreeMode() {
	if (!treeApi()) { ensureSidebar('right', () => focusEl(byId('science-tree'))); return; }
	clearPending();
	ensureSidebar('right', () => {
		shortcuts.treeActive = true; shortcuts.treeHl = null;
		tree.setAllOpen(false);
		requestAnimationFrame(() => {
			if (!shortcuts.treeActive) return;
			refreshTreeHints(); setPending('ft');
		});
	});
}
function exitTreeMode(reexpand) {
	if (!shortcuts.treeActive) return;
	shortcuts.treeActive = false; shortcuts.treeHl = null;
	clearHints(); clearNavHighlight(byId('science-tree')); clearPending();
	if (reexpand) tree.setAllOpen(true);
}
async function treeDigit(n) {
	const row = treeCandidates()[n - 1];
	if (!row) return;
	const id = row.getAttribute('data-id'), node = tree.node(id);
	if (node && node.children.length && !tree.isOpen(id)) {
		tree.toggleOpen(id);
		await tick();
		if (!shortcuts.treeActive) return;
	}
	shortcuts.treeHl = id; refreshTreeHints(); setPending('ft');
	reveal(treeRowById(shortcuts.treeHl));
}
function treeCommit() {
	if (shortcuts.treeHl && tree.node(shortcuts.treeHl)) { tree.toggleNode(shortcuts.treeHl); filterState.apply(); }
	exitTreeMode(true);
}
function handleTreeKey(e) {
	if (e.key === 'Enter') treeCommit();
	else if (e.key.length === 1 && e.key >= '1' && e.key <= '9') treeDigit(parseInt(e.key, 10));
	else if (e.key.length === 1 && e.key.toLowerCase() === 'd') {
		exitTreeMode(true);
		if (isListView()) { tree.bulkCheck(false); filterState.apply(); }
	}
}

/* ---- Copy & clear ---- */
const COPY_FORMATS = { l: ['latex', 'LaTeX'], u: ['unicode', 'Unicode'], p: ['png', 'PNG'], v: ['svg', 'SVG'] };
const CLEAR_DEFS = {
	a: { ids: ['dim-reset', 'qty-reset', 'diff-reset', 'tree-select-all'], key: 'heading.all', fb: 'All' },
	q: { ids: ['qty-reset'], key: 'detail.quantity', fb: 'Quantity' },
	d: { ids: ['dim-reset'], key: 'filter.dimension', fb: 'Dimension' },
	r: { ids: ['diff-reset'], key: 'detail.difficulty', fb: 'Difficulty' },
	t: { ids: ['tree-select-all'], key: 'nav.tree', fb: 'Tree' }
};
function clearFilters(which) {
	if (!isListView() || !CLEAR_DEFS[which]) return;
	CLEAR_DEFS[which].ids.forEach((id) => clickFirst('#' + id));
}
function handleCopyKey(k) {
	if (COPY_FORMATS[k]) { if (byId('formula-tex')) copyFormula(COPY_FORMATS[k][0]); }
	else if (k === 's') { if (byId('formula-sql-modal')) overlays.formulaSql = true; }
	else if (CLEAR_DEFS[k]) clearFilters(k);
	return true;
}

/* ---- Selection & print ---- */
function handleSelectKey(k) {
	const lk = (k || '').toLowerCase();
	if (lk === 's') selection.setSelectMode(!selection.isSelectMode());
	else if (lk === 'a') selection.onContextSelect(currentUrl().pathname);
	else if (lk === 'o') selection.onShowToggle();
	else if (lk === 'p') printShortcut();
	else if (lk === 'y') selection.copyShareLink();
	return true;
}

/* ---- Pending-prefix indicator ---- */
const PENDING_STATIC = {
	g: [
		['f', 'nav.formulas', 'Formulas'],
		['q', 'detail.quantities', 'Quantities'],
		['c', 'settings.create', 'Create'],
		['h', 'shortcut.go_home', 'Home']
	],
	s: [
		['s', 'tooltip.select_mode', 'Select'],
		['a', 'print.add_all', 'Add all'],
		['o', 'tooltip.show_selected', 'Show selected only'],
		['p', 'tooltip.print_list', 'Print'],
		['y', 'print.share_link', 'Share']
	]
};
const filterPendingOptions = () => [
	['q', ui('detail.quantity', 'Quantity')],
	['Q', modeToggleLabel(false)],
	['d', ui('filter.dimension', 'Dimension')],
	['D', modeToggleLabel(true)],
	['s', ui('sort.section', 'Sort')],
	['r', ui('detail.difficulty_min', 'Minimum difficulty')],
	['R', ui('detail.difficulty_max', 'Maximum difficulty')],
	['t', ui('nav.tree', 'Tree')]
];
const dimOpPendingOptions = () => [['l', opSymbol('leq')], ['g', opSymbol('geq')], ['e', opSymbol('eq')]];
const dimOpHint = () => [opSymbol('eq'), opSymbol('leq'), opSymbol('geq')].join('/');
function copyPendingOptions() {
	const opts = [];
	if (byId('formula-tex')) Object.keys(COPY_FORMATS).forEach((k) => opts.push([k, COPY_FORMATS[k][1]]));
	if (byId('formula-sql-modal')) opts.push(['s', 'SQL']);
	if (isListView()) Object.keys(CLEAR_DEFS).forEach((k) => opts.push([k, ui(CLEAR_DEFS[k].key, CLEAR_DEFS[k].fb)]));
	return opts;
}
function diffPendingOptions(isMax) {
	const key = isMax ? 'detail.difficulty_max' : 'detail.difficulty_min';
	const fallback = isMax ? 'Maximum difficulty' : 'Minimum difficulty';
	const label = ui(key, fallback);
	return [['0-9', label + ' (0 = 10)']];
}
function treePendingOptions() {
	const n = treeCandidates().slice(0, 9).length;
	return [
		[n > 1 ? '1–' + n : '1', ui('shortcut.tree_pick', 'expand / highlight')],
		['Enter', ui('shortcut.tree_toggle', 'toggle checkbox')],
		['d', ui('filter.deselect_all', 'Deselect all topics')],
		['Esc', ui('shortcut.tree_exit', 're-expand & exit')]
	];
}
function dotMenuOptions() {
	const list = isListView(), nav = list || isDetailView(), horiz = nav && listPath() !== '/search';
	const opts = [
		['/', ui('tooltip.focus_search', 'Search')],
		['?', ui('shortcut.help_toggle', 'Shortcuts')],
		['[', ui('tooltip.toggle_sidebar', 'Sidebar')],
		[']', ui('tooltip.toggle_tree', 'Tree')],
		['g', ui('shortcut.dot_go', 'Go…')]
	];
	if (list) opts.push(['f', ui('shortcut.section_filters', 'Filter…')]);
	opts.push(['s', ui('shortcut.section_select', 'Select…')]);
	if (byId('formula-tex')) opts.push(['c', ui('shortcut.section_copy', 'Copy…')]);
	else if (list) opts.push(['c', ui('shortcut.section_clear', 'Clear…')]);
	if (nav) {
		opts.push(['j/k', ui('shortcut.list_move', 'Move')]);
		if (horiz) opts.push(['h/l', ui('shortcut.list_horizontal', 'Left/right')]);
		opts.push(['Enter', ui('shortcut.list_open', 'Open')], ['Tab', ui('detail.links', 'Links')]);
	}
	const lm = document.querySelector('[data-load-more-btn]');
	if (list && lm && lm.offsetParent !== null) opts.push(['m', ui('list.load_more', 'Load more')]);
	if (byId('equation')) opts.push(['e', ui('create.equation', 'Equation')]);
	opts.push(['Esc', ui('shortcut.esc_close', 'Close')]);
	return opts;
}
function pendingOptions(p) {
	if (p === '.') return dotMenuOptions();
	if (p === 'f') return filterPendingOptions();
	if (p === 'fr') return diffPendingOptions(false);
	if (p === 'fR') return diffPendingOptions(true);
	if (p === 'fde') return dimOpPendingOptions();
	if (p === 'fd' || p === 'fdo') {
		const opts = dimGroupedOptions();
		if (p === 'fd') opts.push(['e', dimOpHint()]);
		return opts.concat([
			['f', ui('filter.fill_zeros', 'Set empty dimension fields to 0')],
			['b', ui('detail.base_quantities', 'Base quantities')]
		]);
	}
	if (p === 'fs') return sortLetterOptions();
	if (p === 'c') return copyPendingOptions();
	if (p === 'ft') return treePendingOptions();
	return (PENDING_STATIC[p] || []).map((opt) =>
		opt.length > 2 ? [opt[0], ui(opt[1], opt[2])] : [opt[0], opt[1] || '']
	);
}

/* ---- Shortcut dialog data ---- */
const R = (html, labelKey, labelFallback) => ({ html, labelKey, labelFallback });
const K = (...keys) => keys.map((k) => '<kbd>' + k + '</kbd>').join(' ');
const SEP = ' / ';
export const SHORTCUT_SECTIONS = [
	{ titleKey: 'shortcut.section_global', titleFallback: 'Global', rows: [
		R(K('/') + SEP + K('Ctrl K'), 'tooltip.focus_search', 'Focus search ( / )'),
		R(K('Ctrl') + ' + ' + K(','), 'tooltip.settings', 'Settings'),
		R(K('?'), 'shortcut.help_toggle', 'Show or hide this dialog'),
		R(K('.'), 'shortcut.dot_menu', 'Show available keys'),
		R(K('[') + SEP + K('Ctrl B'), 'tooltip.toggle_sidebar', 'Toggle sidebar'),
		R(K(']') + SEP + K('Ctrl Shift B'), 'tooltip.toggle_tree', 'Toggle tree'),
		R(K('g', 'f') + SEP + K('Alt 1'), 'nav.formulas', 'Formulas'),
		R(K('g', 'q') + SEP + K('Alt 2'), 'detail.quantities', 'Quantities'),
		R(K('g', 'c'), 'settings.create', 'Create'),
		R(K('g', 'h'), 'shortcut.go_home', 'Home'),
		R(K('v'), 'tooltip.select_mode', 'Select'),
		R(K('p') + SEP + K('Ctrl P'), 'tooltip.print_list', 'Print'),
		R(K('Esc'), 'shortcut.esc_close', 'Close dialog, menu or highlight, or clear search')
	]},
	{ titleKey: 'shortcut.section_select', titleFallback: 'Selection & print', rows: [
		R(K('s', 's') + SEP + K('v'), 'tooltip.select_mode', 'Select'),
		R(K('x') + SEP + K('Space'), 'shortcut.select_item', 'Toggle current item'),
		R(K('s', 'a'), 'print.add_all', 'Add all'),
		R(K('s', 'o'), 'tooltip.show_selected', 'Show selected only'),
		R(K('s', 'p') + SEP + K('p') + SEP + K('Ctrl P'), 'tooltip.print_list', 'Print'),
		R(K('s', 'y'), 'print.share_link', 'Share')
	]},
	{ titleKey: 'shortcut.section_filters', titleFallback: 'Filters', rows: [
		R(K('f', 'q'), 'detail.quantity', 'Quantity'),
		{ labelFn: () => modeToggleLabel(false), html: K('f', 'Q') },
		R(K('f', 'd'), 'filter.dimension', 'Dimension'),
		{ labelFn: () => modeToggleLabel(true), html: K('f', 'D') },
		R(K('f', 'd', 'f'), 'filter.fill_zeros', 'Set empty dimension fields to 0'),
		R(K('f', 'd', 'b'), 'detail.base_quantities', 'Base quantities'),
		R(K('f', 's'), 'sort.section', 'Sort'),
		R(K('f', 'r', '0') + '–' + K('9') + ' (0 = 10)', 'detail.difficulty_min', 'Minimum difficulty'),
		R(K('f', 'R', '0') + '–' + K('9') + ' (0 = 10)', 'detail.difficulty_max', 'Maximum difficulty'),
		R(K('f', 't'), 'nav.tree', 'Tree'),
		R(K('f', 't', 'd'), 'filter.deselect_all', 'Deselect all topics')
	]},
	{ titleKey: 'shortcut.section_lists', titleFallback: 'Results & details', rows: [
		R(K('j') + SEP + K('k') + SEP + K('↑') + SEP + K('↓'), 'shortcut.list_move', 'Move up / down'),
		R(K('h') + SEP + K('l') + SEP + K('←') + SEP + K('→'), 'shortcut.list_horizontal', 'Move left / right'),
		R(K('Enter'), 'shortcut.list_open', 'Open'),
		R(K('Tab'), 'detail.links', 'Links'),
		R(K('m'), 'list.load_more', 'Load more')
	]},
	{ titleKey: 'shortcut.section_copy', titleFallback: 'Copy formula as', rows: 'copy' },
	{ titleKey: 'shortcut.section_clear', titleFallback: 'Clear filter', rows: 'clear' },
	{ titleKey: 'settings.create', titleFallback: 'Create', rows: [
		R(K('Ctrl Enter'), 'shortcut.create_continue', 'Continue to SQL'),
		R(K('e'), 'create.equation', 'Equation')
	]}
];
function prefixDialogRows(keys, labelOf) {
	return keys.map((k) => {
		const L = labelOf(k);
		return { html: K('c', k), label: typeof L === 'string' ? L : ui(L[0], L[1]) };
	});
}

/* ---- Settings menu ---- */
const settingsFocusables = () => {
	const m = byId('settings-menu');
	return m ? qsa('button, a[href], select', m).filter((el) => el.offsetParent !== null) : [];
};
async function openSettings() {
	clearPending();
	if (shortcuts.modalOpen) closeShortcuts();
	shell.settingsOpen = true;
	await tick();
	if (!shell.settingsOpen) return false;
	const items = settingsFocusables();
	if (items.length) focusEl(items[0]);
	return true;
}
function closeSettings() {
	if (!shell.settingsOpen) return false;
	shell.settingsOpen = false;
	const btn = document.querySelector('.settings-wrap .topbar-btn');
	if (btn) focusEl(btn);
	return true;
}

/* ---- Escape chain ---- */
function escChain() {
	const attempts = [
		() => {
			if (!shortcuts.pending) return false;
			pendingDimOp = null;
			clearPending();
			return true;
		},
		() => {
			if (!shortcuts.treeActive) return false;
			exitTreeMode(true);
			return true;
		},
		() => demoteNavLink(),
		() => {
			if (!navHighlightEl()) return false;
			clearNavHighlight();
			focusBody();
			return true;
		},
		() => closeSettings(),
		() => {
			if (!shortcuts.modalOpen) return false;
			shortcuts.modalOpen = false;
			return true;
		},
		() => {
			if (!print.edit) return false;
			print.closeEdit();
			return true;
		},
		() => {
			if (!print.open) return false;
			print.closeDialog();
			return true;
		},
		() => {
			if (!overlays.formulaSql) return false;
			overlays.formulaSql = false;
			return true;
		},
		() => {
			if (!overlays.createWizard) return false;
			overlays.createWizard = false;
			return true;
		},
		() => {
			const open = document.querySelector('.cselect-trigger.open');
			if (!open) return false;
			open.click();
			return true;
		},
		() => {
			const si = document.querySelector('.topbar-search input[name="q"]');
			if (!si || document.activeElement !== si) return false;
			const url = currentUrl();
			const hadQ = url.searchParams.has('q');
			si.value = '';
			si.blur();
			if (hadQ) {
				url.searchParams.delete('q');
				const qs = url.searchParams.toString();
				if (url.pathname === '/search') {
					navigateTo(url.pathname + (qs ? '?' + qs : ''), { replaceState: true });
				} else {
					replaceUrl(url);
				}
			}
			return true;
		},
		() => {
			const ae = document.activeElement;
			if (!ae || ae === document.body || !ae.blur) return false;
			ae.blur();
			return true;
		}
	];
	for (const fn of attempts) {
		try {
			if (fn() === true) return true;
		} catch {}
	}
	return false;
}

const suggestionsOwnKeys = () => {
	const s = byId('search-suggestions'), q = byId('qty-results');
	return !!((s && s.classList.contains('open')) || (q && q.classList.contains('open')));
};
const moveVertical = (dir) => (isDetailView() ? moveDetail(dir, 'vertical') : moveContainer(dir, 'vertical'));
function handleHorizontal(dir) {
	if (isDetailView()) {
		if (dir > 0) return navHighlightEl() ? detailDrillOrNext() : false;
		const hCur = navHighlightEl();
		if (linkModeActive() && hCur?.classList?.contains('formula-card')) { focusBody(); return true; }
		return demoteNavLink() || moveDetail(-1, 'horizontal');
	}
	if (listPath() === '/quantities') {
		const lCur = navHighlightEl();
		if (!lCur) return false;
		if (dir < 0) return demoteNavLink();
		if (linkModeActive()) return stepLinks(listLinks(), 1);
		return focusLink(lCur.tagName === 'A' ? lCur : lCur.querySelector('a'));
	}
	return listPath() === '/formulas' ? moveContainer(dir, 'horizontal') : false;
}

/* Single-key actions, shared by the normal flow and the dot menu. */
function handleTopKey(e) {
	if (e.key === 'Tab' && !e.shiftKey) {
		const tabCur = navHighlightEl(), tabAe = document.activeElement;
		if (tabCur && tabAe && !isEditable(tabAe) && !tabAe.closest?.('a')) {
			if (isDetailView()) { e.preventDefault(); detailDrillOrNext(); return; }
			const tabFirst = tabCur.tagName === 'A' ? tabCur : tabCur.querySelector('a');
			if (tabFirst) { e.preventDefault(); focusLink(tabFirst); }
			return;
		}
	}
	if (e.key === 'Enter') {
		const entCur = navHighlightEl(), entAe = document.activeElement;
		if (entCur && (!entAe || entAe === document.body)) {
			const entLink = entCur.tagName === 'A' ? entCur : detailFocusable(entCur, 'a');
			if (entLink) { e.preventDefault(); entLink.click(); return; }
			if (isDetailView()) {
				const entBtn = entCur.querySelector ? entCur.querySelector('button:not([disabled])') : null;
				if (entBtn) {
					e.preventDefault(); entBtn.click();
					if (entCur.classList?.contains('si-toggle-row')) focusSiBaseUnit(entCur);
					return;
				}
			}
		}
		return;
	}
	const focusEquation = () => { const el = byId('equation'); if (el) { e.preventDefault(); focusEl(el); } };
	const arrow = (fn) => () => { if (fn()) e.preventDefault(); };
	const TOP_KEYS = {
		'/': () => { e.preventDefault(); focusSearch(); },
		'?': () => { e.preventDefault(); toggleShortcuts(); },
		'.': () => setPending('.'),
		'[': () => shell.toggleSidebar('left'),
		']': () => shell.toggleSidebar('right'),
		g: () => setPending('g'),
		f: () => { if (isListView()) setPending('f'); },
		c: () => { if (byId('formula-tex') || isListView()) setPending('c'); },
		s: () => setPending('s'),
		j: () => moveVertical(1),
		k: () => moveVertical(-1),
		h: () => handleHorizontal(-1),
		l: () => handleHorizontal(1),
		m: () => { if (isListView()) loadMore(); },
		v: () => selection.setSelectMode(!selection.isSelectMode()),
		p: () => printShortcut(e),
		e: focusEquation,
		E: focusEquation,
		ArrowDown: arrow(() => moveVertical(1)),
		ArrowUp: arrow(() => moveVertical(-1)),
		ArrowLeft: arrow(() => handleHorizontal(-1)),
		ArrowRight: arrow(() => handleHorizontal(1))
	};
	if (TOP_KEYS[e.key]) TOP_KEYS[e.key]();
}

function gotoView(which) {
	clearPending();
	if (which === 'formulas') navigateTo(viewUrl('formulas', true));
	else if (which === 'quantities') navigateTo(viewUrl('quantities', true));
	else if (which === 'create') navigateTo('/create');
	else navigateTo('/formulas');
}

const PENDING_HANDLERS = {
	g: (k) => {
		const key = String(k).toLowerCase();
		if (key === 'f') gotoView('formulas');
		else if (key === 'q') gotoView('quantities');
		else if (key === 'c') gotoView('create');
		else if (key === 'h') gotoView('home');
	},
	s: handleSelectKey,
	f: handleFilterKey,
	fr: (k) => setDiffBound(false, k),
	fR: (k) => setDiffBound(true, k),
	c: (k) => handleCopyKey(k.toLowerCase())
};

/* ---- x/Space select toggle ---- */
function selectToggleKey(e) {
	if (e.ctrlKey || e.metaKey || e.altKey || isDetailView() || !selection.isSelectMode()) return false;
	if (e.key !== ' ' && e.key !== 'x' && e.key !== 'X') return false;
	const ae = document.activeElement;
	if (ae && ae.tagName && /^(INPUT|TEXTAREA|SELECT|BUTTON)$/.test(ae.tagName)) return false;
	const cur = byId('main-content')?.querySelector('.kb-current');
	if (!cur) return false;
	const a = cur.tagName === 'A' ? cur : cur.querySelector('a[href*="/formula/"], a[href*="/quantity/"]');
	const m = a ? String(a.getAttribute('href')).match(/^\/(formula|quantity)\/([^/?#]+)/) : null;
	if (!m) return false;
	e.preventDefault(); e.stopPropagation();
	const id = decodeURIComponent(m[2]);
	selection.toggleId(m[1], id, selection.itemName(id, cur));
	return true;
}

/* ---- The store ---- */
class Shortcuts {
	pending = $state(null);
	pendingAt = 0;
	#pendingTimer = null;
	modalOpen = $state(false);
	treeActive = $state(false);
	treeHl = null;
	#installed = false;
	#pillEl = null;

	registerPill(el) { this.#pillEl = el; this.#syncPillPos(); }
	#syncPillPos() {
		const el = this.#pillEl;
		if (!el || !this.pending) return;
		const main = byId('main-content');
		if (!main?.getBoundingClientRect) return;
		try {
			const r = main.getBoundingClientRect();
			const w = window.innerWidth || document.documentElement.clientWidth || 0;
			el.style.left = Math.max(0, Math.min(w, r.left)) + 'px';
			el.style.right = Math.max(0, Math.min(w, w - r.right)) + 'px';
		} catch {}
	}
	options() { return pendingOptions(this.pending); }
	setPending(p) {
		if (p === null && this.treeActive) {
			exitTreeMode(true);
			return;
		}
		this.pending = p; this.pendingAt = Date.now();
		clearTimeout(this.#pendingTimer); this.#pendingTimer = null;
		if (p === null) pendingDimOp = null;
		else {
			this.#pendingTimer = setTimeout(() => {
				this.#pendingTimer = null;
				if (this.pending === p) { pendingDimOp = null; clearPending(); }
			}, SEQ_MS);
		}
		requestAnimationFrame(() => this.#syncPillPos());
	}
	sectionRows(sec) {
		if (sec.rows === 'copy') {
			const keys = Object.keys(COPY_FORMATS);
			const withSql = byId('formula-sql-modal') ? keys.concat(['s']) : keys;
			return prefixDialogRows(withSql, (k) => (k === 's' ? 'SQL' : COPY_FORMATS[k][1]));
		}
		if (sec.rows === 'clear') {
			return prefixDialogRows(Object.keys(CLEAR_DEFS), (k) => [
				CLEAR_DEFS[k].key,
				CLEAR_DEFS[k].fb
			]);
		}
		return sec.rows.map((r) => ({
			html: r.html,
			label:
				'label' in r
					? r.label
					: r.labelFn
						? r.labelFn()
						: ui(r.labelKey, r.labelFallback)
		}));
	}
	openModal() { clearPending(); shell.settingsOpen = false; this.modalOpen = true; }
	toggleModal() { this.modalOpen ? (this.modalOpen = false) : this.openModal(); }

	install() {
		if (this.#installed) return;
		this.#installed = true;
		document.addEventListener('focusin', (e) => {
			const tg = e.target;
			if (!tg || tg === document.body || tg === document || !tg.closest) return;
			const link =
				tg.closest('.formula-card a') ||
				tg.closest('tbody[data-list-container] a') ||
				tg.closest('#main-content .detail-section table tbody tr a') ||
				tg.closest('#main-content .detail-section .link-list a');
			if (link) setNavHighlight(link); else clearNavHighlight();
		});
		window.addEventListener('resize', () => this.#syncPillPos());
		document.addEventListener('keydown', (e) => {
			if ((e.ctrlKey || e.metaKey) && !e.altKey) {
				if (e.key === 'Enter') {
					if (byId('create-form')) {
						const cont = byId('continue-btn');
						if (cont) {
							e.preventDefault();
							cont.click();
						}
					}
					return;
				}
				if (e.key === ',') {
					e.preventDefault();
					if (shell.settingsOpen) closeSettings();
					else openSettings();
					return;
				}
				if (e.key === 'k' || e.key === 'K') { e.preventDefault(); focusSearch(); return; }
				if (e.key === 'p' || e.key === 'P') { printShortcut(e); return; }
				if ((e.key === 'b' || e.key === 'B') && !e.shiftKey) { e.preventDefault(); shell.toggleSidebar('left'); return; }
				if (e.key === 'B' && e.shiftKey) { e.preventDefault(); shell.toggleSidebar('right'); return; }
				return;
			}
			if (e.altKey && !e.ctrlKey && !e.metaKey) {
				const ak = (e.key || '').toLowerCase();
				if (ak === '1') { e.preventDefault(); gotoView('formulas'); }
				else if (ak === '2') { e.preventDefault(); gotoView('quantities'); }
				else if (ak === ']') { e.preventDefault(); shell.toggleSidebar('right'); }
				return;
			}
			if (e.key === 'Escape') { escChain(); return; }
			if (e.ctrlKey || e.metaKey || e.altKey) return;
			if (shell.settingsOpen) {
				const sAe = document.activeElement;
				if (sAe?.closest?.('#settings-menu')) {
					if (['j', 'l', 'ArrowDown', 'ArrowRight'].includes(e.key)) {
						e.preventDefault();
						this.#moveSettingsFocus(1);
						return;
					}
					if (['k', 'h', 'ArrowUp', 'ArrowLeft'].includes(e.key)) {
						e.preventDefault();
						this.#moveSettingsFocus(-1);
						return;
					}
				}
			}
			if (isEditable(document.activeElement)) {
				if (this.treeActive) exitTreeMode(true);
				if (!isModifierKey(e)) clearPending();
				return;
			}
			if (this.treeActive) {
				if (e.key === '/' || e.key === '?') exitTreeMode(true);
				else { handleTreeKey(e); return; }
			}
			if (selectToggleKey(e)) return;
			if (this.pending) {
				if (isModifierKey(e)) return;
				const p = this.pending, age = Date.now() - this.pendingAt;
				clearPending();
				if (age <= SEQ_MS && e.key !== 'Tab' && e.key !== 'Enter') {
					if (e.key.length === 1) e.preventDefault();
					if (p === '.') { if (e.key !== '.') handleTopKey(e); }
					else if (e.key === '.') setPending('.');
					else if (PENDING_HANDLERS[p]) PENDING_HANDLERS[p](e.key);
					else if (p === 'fd' || p === 'fde' || p === 'fdo') {
						const key = e.key.length === 1 ? e.key.toLowerCase() : e.key;
						handleDimKey(key, e.key.length === 1 && e.shiftKey, p);
					}
					else if (p === 'fs') handleSortKey(e.key);
					return;
				}
			}
			if (suggestionsOwnKeys()) { if (e.key === '?') { e.preventDefault(); toggleShortcuts(); } return; }
			handleTopKey(e);
		});
	}
	#moveSettingsFocus(dir) {
		const m = byId('settings-menu');
		if (!m) return false;
		const items = qsa('button, a[href], select', m).filter((el) => el.offsetParent !== null);
		if (!items.length) return false;
		const idx = items.indexOf(document.activeElement);
		focusEl(items[idx === -1 ? (dir > 0 ? 0 : items.length - 1) : (idx + dir + items.length) % items.length]);
		return true;
	}
}

export const shortcuts = (globalThis.__sfShortcuts ||= new Shortcuts());
export function openShortcuts() { shortcuts.openModal(); }
export function closeShortcuts() { shortcuts.modalOpen = false; }
const toggleShortcuts = () => shortcuts.toggleModal();
const setPending = (p) => shortcuts.setPending(p);
const clearPending = () => shortcuts.setPending(null);
