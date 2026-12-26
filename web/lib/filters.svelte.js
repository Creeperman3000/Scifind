import { tick, untrack } from 'svelte';
import {
	navigateTo,
	currentUrl,
	getJSON,
	dimensionSymbols
} from '$lib/core.svelte.js';

export function setParam(sp, k, v, keep) {
	if (keep) sp.set(k, v);
	else sp.delete(k);
}

export function stripParams(params, keys) {
	for (const k of keys || []) params.delete(k);
	return params;
}

export const FORMULA_SORT_KEYS = [
	'id',
	'name',
	'diff_asc',
	'diff_desc',
	'topic_tree',
	'topic_alpha',
	'qty'
];
export const QUANTITY_SORT_KEYS = [
	'id',
	'name',
	'diff_asc',
	'diff_desc',
	'topic_tree',
	'topic_alpha'
];
export const SEARCH_SORT_KEYS = ['relevance', 'id', 'name', 'diff_asc', 'diff_desc', 'qty'];

function sortContextFor(url) {
	const path = url.pathname || '';
	const [available, def] = path.startsWith('/search')
		? [SEARCH_SORT_KEYS, 'relevance']
		: path.startsWith('/quantities')
			? [QUANTITY_SORT_KEYS, 'id']
			: [FORMULA_SORT_KEYS, 'id'];
	const raw = url.searchParams.get('sort');
	return { value: available.includes(raw) ? raw : def, available, default: def };
}

/** Integer expression evaluator for dim fields (no eval()). */
export function evalDimExpr(raw) {
	const s = String(raw == null ? '' : raw).replace(/\s+/g, '');
	if (!s || !/^[-+*/%^().0-9]+$/.test(s)) return null;
	let i = 0;
	const peek = () => s[i];
	const fail = () => {
		throw new Error('bad');
	};

	function expr() {
		let v = term();
		while (peek() === '+' || peek() === '-') {
			const op = s[i++];
			const r = term();
			v = op === '+' ? v + r : v - r;
		}
		return v;
	}

	function term() {
		let v = power();
		while (peek() === '*' || peek() === '/' || peek() === '%') {
			const op = s[i++];
			const r = power();
			if ((op === '/' || op === '%') && r === 0) fail();
			v = op === '*' ? v * r : op === '/' ? Math.trunc(v / r) : v % r;
		}
		return v;
	}

	function power() {
		const base = unary();
		return peek() === '^' ? (i++, Math.round(Math.pow(base, power()))) : base;
	}

	function unary() {
		if (peek() === '+') {
			i++;
			return +unary();
		}
		if (peek() === '-') {
			i++;
			return -unary();
		}
		return atom();
	}

	function atom() {
		if (peek() === '(') {
			i++;
			const v = expr();
			if (peek() !== ')') fail();
			i++;
			return v;
		}
		const start = i;
		while (i < s.length && s[i] >= '0' && s[i] <= '9') i++;
		if (start === i) fail();
		return parseInt(s.slice(start, i), 10);
	}

	try {
		const result = expr();
		return i !== s.length || typeof result !== 'number' || !isFinite(result)
			? null
			: Math.round(result);
	} catch {
		return null;
	}
}

export function isFormulasView(path) {
	return (
		path.indexOf('/quantities') === -1 &&
		path.indexOf('/quantity/') === -1 &&
		path.indexOf('/unit/') === -1
	);
}

export const isOrMode = (url, name) => url.searchParams.get(name) === 'or';

/** Rebuild the filter URL from the current URL plus editable filter state. */
export function buildFilterUrl(
	cur,
	{ topics, diffMin, diffMax, dimEntries, qty, sort, availableSorts, defaultSort }
) {
	const url = new URL(cur.href);
	const sp = url.searchParams;
	stripParams(sp, ['topics', 'exclude_all', 'page', 'per_page', 'show_selected']);
	if (url.pathname !== '/search') sp.delete('q');
	if (topics === null) sp.delete('topics');
	else sp.set('topics', topics);
	if (diffMin != null) {
		setParam(sp, 'difficulty_min', Math.round(diffMin), Math.round(diffMin) > 1);
	}
	if (diffMax != null) {
		setParam(sp, 'difficulty_max', Math.round(diffMax), Math.round(diffMax) < 10);
	}
	for (const [d, entry] of Object.entries(dimEntries || {})) {
		for (const suffix of ['_eq', '_geq', '_leq']) sp.delete(d + suffix);
		const parsed = evalDimExpr(entry.val);
		if (parsed !== null) sp.set(d + '_' + (entry.op || 'eq'), parsed);
	}
	setParam(sp, 'qty', (qty || []).join(','), (qty || []).length > 0);
	if ((qty || []).length < 2) sp.delete('qty_mode');
	const dimSetCount = dimensionSymbols().filter((d) =>
		['eq', 'geq', 'leq'].some((op) => sp.get(d + '_' + op) !== null)
	).length;
	if (dimSetCount < 2) sp.delete('dim_mode');
	setParam(
		sp,
		'sort',
		sort,
		sort &&
			(availableSorts || []).indexOf(sort) !== -1 &&
			sort !== (defaultSort || null)
	);
	if (!['/formulas', '/quantities', '/search'].includes(url.pathname)) {
		url.pathname = '/formulas';
	}
	return url;
}

export function viewUrl(view, stripQ) {
	const u = new URL(window.location.toString());
	if (stripQ) u.searchParams.delete('q');
	const qs = u.searchParams.toString();
	return (view === 'quantities' ? '/quantities' : '/formulas') + (qs ? '?' + qs : '');
}

function stripToFilterParams(url) {
	const out = new URLSearchParams(url.searchParams);
	for (const k of [
		'page',
		'per_page',
		'sel',
		'show_selected',
		'sort',
		'q',
		'view',
		'qty',
		'qty_mode',
		'dim_mode'
	]) {
		out.delete(k);
	}
	return out.toString();
}

class TreeStore {
	nodes = $state([]);
	expanded = $state({});
	radioId = $state(null);
	loaded = false;
	version = $state(0);
	#checked = new Set();
	#byId = new Map();
	#parentOf = new Map();
	#pending = null;

	async load(force) {
		if (this.loaded && !force) return;
		if (!force && this.#pending) return this.#pending;
		const run = (async () => {
			const qs = stripToFilterParams(currentUrl());
			const data = await getJSON('/api/tree' + (qs ? '?' + qs : ''));
			this.nodes = data.nodes || [];
			this.#index();
			this.#checked.clear();
			this.#walk(this.nodes, (n) => {
				if (n.state && n.state.checked) this.#setSubtree(n.id, true);
				return true;
			});
			this.setAllOpen(true);
			this.loaded = true;
			this.version++;
		})();
		this.#pending = run;
		try {
			await run;
		} finally {
			if (this.#pending === run) this.#pending = null;
		}
	}

	#index() {
		this.#byId.clear();
		this.#parentOf.clear();
		const stack = this.nodes.map((n) => [n, null]);
		while (stack.length) {
			const [n, parent] = stack.pop();
			n.children = n.children || [];
			this.#byId.set(n.id, n);
			this.#parentOf.set(n.id, parent);
			for (const c of n.children) stack.push([c, n]);
		}
	}

	#walk(roots, fn) {
		const stack = [...roots].reverse();
		while (stack.length) {
			const n = stack.pop();
			if (fn(n) === false) continue;
			for (let i = n.children.length - 1; i >= 0; i--) stack.push(n.children[i]);
		}
	}

	node(id) {
		return this.#byId.get(id) || null;
	}

	parent(id) {
		return this.#parentOf.get(id) || null;
	}

	isOpen(id) {
		return !!this.expanded[id];
	}

	toggleOpen(id) {
		this.expanded[id] = !this.expanded[id];
	}

	setAllOpen(open) {
		const exp = {};
		if (open) {
			this.#walk(this.nodes, (n) => {
				if (n.children.length) exp[n.id] = true;
			});
		}
		this.expanded = exp;
	}

	isChecked(id) {
		return this.#checked.has(id);
	}

	isIndeterminate(id) {
		if (this.#checked.has(id)) return false;
		const node = this.#byId.get(id);
		if (!node) return false;
		const stack = [...(node.children || [])];
		while (stack.length) {
			const n = stack.pop();
			if (this.#checked.has(n.id)) return true;
			stack.push(...(n.children || []));
		}
		return false;
	}

	#setSubtree(id, value) {
		const node = this.#byId.get(id);
		if (!node) return;
		this.#walk([node], (n) => {
			if (value) this.#checked.add(n.id);
			else this.#checked.delete(n.id);
		});
	}

	#recalcAncestors(id) {
		for (let p = this.#parentOf.get(id); p; p = this.#parentOf.get(p.id)) {
			if (p.children.every((c) => this.#checked.has(c.id))) this.#checked.add(p.id);
			else this.#checked.delete(p.id);
		}
	}

	toggleNode(id) {
		if (!this.#byId.has(id)) return;
		this.#setSubtree(id, !this.#checked.has(id));
		this.#recalcAncestors(id);
		this.version++;
	}

	topCheckedIds() {
		const ids = [];
		const visit = (list) => {
			for (const n of list) {
				if (this.#checked.has(n.id)) ids.push(n.id);
				else visit(n.children);
			}
		};
		visit(this.nodes);
		return ids;
	}

	allRootNodesChecked() {
		return this.nodes.length > 0 && this.nodes.every((n) => this.#checked.has(n.id));
	}

	bulkCheck(value) {
		this.#checked.clear();
		if (value) this.#walk(this.nodes, (n) => this.#checked.add(n.id));
		this.version++;
	}

	/** Topics absent = all checked; '' / exclude_all = none; else listed ids. */
	restoreFromUrl(url) {
		const topicsParam = url.searchParams.get('topics');
		const excludeAll = url.searchParams.get('exclude_all') === '1';
		this.#checked.clear();
		if (!excludeAll && topicsParam !== '') {
			if (topicsParam === null) {
				this.#walk(this.nodes, (n) => this.#checked.add(n.id));
			} else {
				for (const id of topicsParam.split(',')) this.#setSubtree(id, true);
			}
		}
		this.version++;
	}

	setRadio(id) {
		this.radioId = id || null;
		this.version++;
	}
}

export const tree = new TreeStore();

class FilterState {
	dims = $state({});
	qty = $state([]);
	diffMin = $state(1);
	diffMax = $state(10);
	sort = $state({ value: 'id', available: FORMULA_SORT_KEYS, default: 'id' });
	restoredVersion = $state(0);

	initFromUrl(url) {
		this.sort = sortContextFor(url);
		const dims = {};
		for (const d of dimensionSymbols()) {
			let op = 'eq';
			let val = null;
			for (const o of ['eq', 'geq', 'leq']) {
				const v = url.searchParams.get(d + '_' + o);
				if (v !== null) {
					op = o;
					val = v;
				}
			}
			dims[d] = { op, val: val !== null ? val : '' };
		}
		this.dims = dims;
		this.qty = (url.searchParams.get('qty') || '').split(',').filter(Boolean);
		const dMin = parseInt(url.searchParams.get('difficulty_min'), 10);
		const dMax = parseInt(url.searchParams.get('difficulty_max'), 10);
		this.diffMin = isNaN(dMin) ? 1 : dMin;
		this.diffMax = isNaN(dMax) ? 10 : dMax;
		untrack(() => this.restoredVersion++);
	}

	setSortContext(payload) {
		this.sort = {
			value: payload.sort,
			available: payload.available_sorts || [],
			default: payload.default_sort
		};
	}

	setSort(key) {
		if ((this.sort.available || []).indexOf(key) === -1) return;
		this.sort = { ...this.sort, value: key };
		this.apply();
	}

	apply() {
		const url = currentUrl();
		const keepTopicParams = !tree.loaded;
		let topics;
		if (keepTopicParams) topics = url.searchParams.get('topics');
		else if (tree.allRootNodesChecked()) topics = null;
		else topics = tree.topCheckedIds().join(',');
		const target = buildFilterUrl(url, {
			topics,
			diffMin: this.diffMin,
			diffMax: this.diffMax,
			dimEntries: this.dims,
			qty: this.qty,
			sort: this.sort.value,
			availableSorts: this.sort.available,
			defaultSort: this.sort.default
		});
		if (keepTopicParams && url.searchParams.has('exclude_all')) {
			target.searchParams.set('exclude_all', '1');
		}
		const qs = target.searchParams.toString();
		navigateTo(target.pathname + (qs ? '?' + qs : ''), { force: true });
	}

	#clearDims() {
		this.dims = Object.fromEntries(
			Object.keys(this.dims).map((d) => [d, { op: 'eq', val: '' }])
		);
	}

	resetDims() {
		this.#clearDims();
		this.apply();
	}

	setDim(d, patch) {
		const cur = this.dims[d] || { op: 'eq', val: '' };
		this.dims = { ...this.dims, [d]: { ...cur, ...patch } };
	}

	setDimOp(d, op) {
		this.setDim(d, { op });
		this.apply();
	}

	resetQty() {
		this.qty = [];
		this.apply();
	}

	addQty(id) {
		if (this.qty.indexOf(id) !== -1) return;
		this.qty = [...this.qty, id];
		this.apply();
	}

	removeQty(id) {
		this.qty = this.qty.filter((x) => x !== id);
		this.apply();
	}

	resetDiff() {
		this.diffMin = 1;
		this.diffMax = 10;
		this.apply();
	}

	resetAll() {
		this.#clearDims();
		this.qty = [];
		this.diffMin = 1;
		this.diffMax = 10;
		this.apply();
	}

	setDiffBound(isMax, v) {
		let min = isMax ? this.diffMin : v;
		let max = isMax ? v : this.diffMax;
		if (min > max) [min, max] = [max, min];
		this.diffMin = min;
		this.diffMax = max;
		this.apply();
	}
}

export const filterState = new FilterState();

/* ---- Shell state: breakpoints, sidebar open states, search expansion ---- */
export function currentBreakpoint() {
	const w = window.innerWidth;
	return w >= 1024 ? 'pc' : w >= 768 ? 'tablet' : 'mobile';
}

class Shell {
	leftOpen = $state(true);
	rightOpen = $state(true);
	bp = $state('pc');
	searchOpen = $state(false);
	settingsOpen = $state(false);
	#lastWidth = null;

	init() {
		this.#syncOnResize();
		const handler = () => this.#syncOnResize();
		for (const q of ['(min-width: 768px)', '(min-width: 1024px)', '(width < 768px)']) {
			window.matchMedia(q).addEventListener?.('change', handler);
		}
		window.addEventListener('resize', handler);
	}

	#syncOnResize() {
		const bp = currentBreakpoint();
		const w = window.innerWidth;
		if (bp === this.bp && w === this.#lastWidth) return;
		this.bp = bp;
		document.documentElement.classList.add('suppress-transitions');
		this.leftOpen = bp !== 'mobile';
		this.rightOpen = bp === 'pc';
		this.#lastWidth = w;
		void document.documentElement.offsetWidth;
		document.documentElement.classList.remove('suppress-transitions');
	}

	isCollapsible(side) {
		return this.bp === 'pc' || (this.bp === 'tablet' && side === 'left');
	}

	isOverlay(side) {
		return this.bp === 'mobile' || (this.bp === 'tablet' && side === 'right');
	}

	setSidebarOpen(side, open) {
		if (open && this.bp === 'mobile') {
			const other = side === 'left' ? 'right' : 'left';
			if (this.isOpen(other)) this.setSidebarOpen(other, false);
		}
		if (open) this.exitSearch();
		if (side === 'left') this.leftOpen = open;
		else this.rightOpen = open;
	}

	toggleSidebar(side) {
		this.setSidebarOpen(side, !this.isOpen(side));
	}

	closeSidebar(side) {
		this.setSidebarOpen(side, false);
	}

	isOpen(side) {
		return side === 'left' ? this.leftOpen : this.rightOpen;
	}

	backdropOpen() {
		const anyOpen =
			this.bp === 'tablet' ? this.rightOpen : this.leftOpen || this.rightOpen;
		return anyOpen && this.bp !== 'pc';
	}

	enterSearch() {
		this.closeSidebar('left');
		this.closeSidebar('right');
		this.searchOpen = true;
		tick().then(() => {
			if (this.searchOpen) document.querySelector('.topbar-search input[name="q"]')?.focus();
		});
	}

	exitSearch(focusAfter) {
		this.searchOpen = false;
		const input = document.querySelector('.topbar-search input[name="q"]');
		if (input) {
			input.value = '';
			if (focusAfter) input.focus();
			else input.blur();
		}
	}

	dockToggleSearch() {
		if (this.searchOpen) this.exitSearch();
		else this.enterSearch();
	}

	dockSetView(view) {
		navigateTo(viewUrl(view, false));
	}
}

export const shell = new Shell();
