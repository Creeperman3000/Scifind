// `?sel=` IS the store: mutations re-encode the selection payload into an s3.
// JSON+base64url token and replaceState the URL; legacy tokens resolve via API.
import { invalidate } from '$app/navigation';
import {
	getJSON,
	showToast,
	ui,
	currentUrl,
	replaceUrl,
	navigateTo
} from '$lib/core.svelte.js';

export const ID_RE = /^[A-Za-z0-9_.\-]{1,80}$/;
const SAFETY_IDS = 5000;
const SAFETY_CUSTOMS = 500;
const SAFETY_TOKENS = 500;
const TOKEN_MAX = 8000;
const PREFIX = 's3.';

const freshStore = () => ({
	f: {},
	cf: [],
	off: {},
	q: {},
	cq: [],
	qoff: {},
	selF: [],
	selQ: []
});

const cleanText = (v, max) => String(v == null ? '' : v).trim().slice(0, max);

function cleanIds(arr) {
	const seen = new Set();
	const out = [];
	for (const raw of arr || []) {
		const id = String(raw || '').trim();
		if (!ID_RE.test(id) || seen.has(id)) continue;
		seen.add(id);
		out.push(id);
		if (out.length === SAFETY_IDS) break;
	}
	return out;
}

function cleanTokens(t) {
	if (!Array.isArray(t) || !t.length || t.length > SAFETY_TOKENS) return null;
	const out = [];
	for (const tok of t) {
		if (!Array.isArray(tok) || !tok.length) return null;
		const kind = tok[0];
		if (kind === 'q') {
			if (
				tok.length < 2 ||
				tok.length > 5 ||
				typeof tok[1] !== 'string' ||
				!ID_RE.test(tok[1])
			) {
				return null;
			}
			const parts = [
				cleanText(tok[2], 100),
				cleanText(tok[3], 200),
				cleanText(tok[4], 200)
			];
			while (parts.length && !parts[parts.length - 1]) parts.pop();
			out.push(['q', tok[1], ...parts]);
		} else if (kind === 'c' || kind === 'o') {
			if (tok.length !== 2 || typeof tok[1] !== 'string' || !ID_RE.test(tok[1])) {
				return null;
			}
			out.push([kind, tok[1]]);
		} else if (kind === 'n') {
			if (tok.length !== 2 || typeof tok[1] !== 'number' || !isFinite(tok[1])) {
				return null;
			}
			out.push(['n', tok[1]]);
		} else {
			return null;
		}
	}
	return out;
}

function cleanFormulaSnap(s) {
	if (!s || typeof s !== 'object') return null;
	const name = cleanText(s.n, 200);
	const tokens = s.t == null ? null : cleanTokens(s.t);
	const eq = cleanText(s.e, 2000);
	if ((s.t != null && tokens === null) || (!name && !tokens)) return null;
	return {
		...(name && { n: name }),
		...(tokens && { t: tokens }),
		...(eq && { e: eq })
	};
}

function cleanQuantitySnap(s) {
	if (!s || typeof s !== 'object') return null;
	const name = cleanText(s.n, 200);
	const sym = cleanText(s.s, 100);
	const unit = cleanText(s.u, 200);
	if (!name && !sym && !unit) return null;
	return {
		...(name && { n: name }),
		...(sym && { s: sym }),
		...(unit && { u: unit })
	};
}

function cleanCustoms(arr, cleanSnap, requireTokens) {
	const out = [];
	const seen = new Set();
	for (const c of (Array.isArray(arr) ? arr : []).slice(0, SAFETY_CUSTOMS)) {
		if (!c || typeof c !== 'object' || !ID_RE.test(c.i || '') || seen.has(c.i)) continue;
		const snap = cleanSnap(c);
		if (snap && (!requireTokens || snap.t)) {
			seen.add(c.i);
			out.push({ i: c.i, ...snap });
		}
	}
	return out;
}

function cleanObj(raw, fn) {
	const out = {};
	if (!raw || typeof raw !== 'object') return out;
	for (const [id, value] of Object.entries(raw).slice(0, SAFETY_CUSTOMS)) {
		if (!ID_RE.test(id)) continue;
		const v = fn(value);
		if (v) out[id] = v;
	}
	return out;
}

function applyPayload(raw) {
	const s = freshStore();
	if (!raw || typeof raw !== 'object') return s;
	s.selF = cleanIds(raw.f);
	s.selQ = cleanIds(raw.q);
	s.f = cleanObj(raw.fo, cleanFormulaSnap);
	s.cf = cleanCustoms(raw.cf, cleanFormulaSnap, true);
	s.q = cleanObj(raw.qo, cleanQuantitySnap);
	s.cq = cleanCustoms(raw.cq, cleanQuantitySnap, false);
	s.off = cleanObj(raw.off, (v) => (v ? 1 : 0));
	s.qoff = cleanObj(raw.qoff, (v) => (v ? 1 : 0));
	return s;
}

const b64url = (bytes) => {
	let bin = '';
	for (const b of bytes) bin += String.fromCharCode(b);
	return btoa(bin).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
};

function encodePayload(payload) {
	const token = PREFIX + b64url(new TextEncoder().encode(JSON.stringify(payload)));
	if (token.length > TOKEN_MAX) throw new Error('selection token too large');
	return token;
}

function decodePayload(token) {
	const body = token.slice(PREFIX.length);
	const pad = '='.repeat((4 - (body.length % 4)) % 4);
	const bin = atob(body.replace(/-/g, '+').replace(/_/g, '/') + pad);
	return JSON.parse(new TextDecoder().decode(Uint8Array.from(bin, (c) => c.charCodeAt(0))));
}

const idOf = (s) => {
	const m = String(s || '').match(/^\/(formula|quantity)\/([^/?#]+)/);
	return m ? { kind: m[1], id: decodeURIComponent(m[2]) } : null;
};

class SelectionStore {
	store = $state(freshStore());
	selectMode = $state(false);
	#mintTimer = null;
	#dirty = false;
	#backup = null;
	#readGen = 0;
	#lastMinted = '';
	#filterCache = new Map();

	constructor() {
		try {
			this.selectMode = sessionStorage.getItem('sf_select_mode') === '1';
		} catch {}
	}

	getF() {
		return cleanIds(this.store.selF);
	}

	getQ() {
		return cleanIds(this.store.selQ);
	}

	isSelectMode() {
		return !!this.selectMode;
	}

	isShowOnly() {
		try {
			return currentUrl().searchParams.get('show_selected') === '1';
		} catch {
			return false;
		}
	}

	snapshotCount() {
		const s = this.store;
		let n = 0;
		for (const c of s.cf) if (c.i && !s.off[c.i]) n++;
		for (const c of s.cq) if (c.i && !s.qoff[c.i]) n++;
		return n;
	}

	hasSelection() {
		return !!(this.getF().length || this.getQ().length || this.snapshotCount());
	}

	isEditedF(id) {
		return !!(id && this.store.f[id]);
	}

	isEditedQ(id) {
		return !!(id && this.store.q[id]);
	}

	isCustomF(id) {
		return this.store.cf.some((c) => c && c.i === id);
	}

	isCustomQ(id) {
		return this.store.cq.some((c) => c && c.i === id);
	}

	setSelectMode(on) {
		this.selectMode = !!on;
		try {
			if (on) sessionStorage.setItem('sf_select_mode', '1');
			else sessionStorage.removeItem('sf_select_mode');
		} catch {}
	}

	selectionPayload() {
		const s = this.store;
		const f = this.getF();
		const q = this.getQ();
		const fo = {};
		const qo = {};
		const off = {};
		const qoff = {};
		for (const id of f) if (s.f[id]) fo[id] = s.f[id];
		for (const id of q) if (s.q[id]) qo[id] = s.q[id];
		for (const k of Object.keys(s.off)) if (ID_RE.test(k)) off[k] = 1;
		for (const k of Object.keys(s.qoff)) if (ID_RE.test(k)) qoff[k] = 1;
		return {
			v: 3,
			f,
			q,
			fo,
			cf: s.cf.filter((c) => c && c.i),
			qo,
			cq: s.cq.filter((c) => c && c.i),
			off,
			qoff
		};
	}

	commit(mutator) {
		if (!this.#dirty) this.#backup = JSON.stringify(this.store);
		mutator();
		this.#dirty = true;
		clearTimeout(this.#mintTimer);
		this.#mintTimer = setTimeout(() => {
			this.#mintTimer = null;
			this.#syncUrlNow();
		}, 250);
	}

	#adopt(token) {
		clearTimeout(this.#mintTimer);
		this.#mintTimer = null;
		this.#lastMinted = token || '';
		try {
			const url = currentUrl();
			if (token) url.searchParams.set('sel', token);
			else url.searchParams.delete('sel');
			replaceUrl(url);
		} catch {}
		this.#dirty = false;
		this.#backup = null;
		if (this.isShowOnly()) invalidate('app:sel');
	}

	#syncUrlNow(after) {
		clearTimeout(this.#mintTimer);
		this.#mintTimer = null;
		if (!this.hasSelection()) {
			this.#dirty = false;
			this.#backup = null;
			if (this.isShowOnly()) {
				this.showUrl(true);
				after?.(true);
				return;
			}
			try {
				const url = currentUrl();
				if (url.searchParams.has('sel')) {
					url.searchParams.delete('sel');
					replaceUrl(url);
				}
				this.#lastMinted = '';
			} catch {}
			after?.(true);
			return;
		}
		try {
			this.#adopt(encodePayload(this.selectionPayload()));
			after?.(true);
		} catch {
			try {
				this.store = applyPayload(JSON.parse(this.#backup || 'null'));
			} catch {
				this.store = freshStore();
			}
			this.#dirty = false;
			this.#backup = null;
			showToast(ui('print.reverted', 'Selection reverted'), 'error');
			after?.(false);
		}
	}

	ensureUrlSynced(after) {
		if (!this.#dirty && !this.#mintTimer) after?.(true);
		else this.#syncUrlNow(after);
	}

	updateSelection(key, arr) {
		const ids = cleanIds(arr);
		this.commit(() => {
			if (key === 'selected_formulas') this.store.selF = ids;
			else this.store.selQ = ids;
		});
		if (!this.hasSelection() && this.isShowOnly()) this.showUrl(true);
	}

	itemName(id, el) {
		const scope = el?.closest?.('.formula-card') || el?.closest?.('tr');
		const nm = scope && (scope.querySelector('.formula-name') || scope.querySelector('a'));
		if (nm && nm.textContent.trim()) return nm.textContent.trim();
		const h = document.querySelector('#main-content h2');
		return (h && h.textContent.trim()) || id;
	}

	toggleId(kind, id, name) {
		const key = kind === 'formula' ? 'selected_formulas' : 'selected_quantities';
		const arr = key === 'selected_formulas' ? this.getF() : this.getQ();
		const i = arr.indexOf(id);
		if (i === -1) arr.push(id);
		else arr.splice(i, 1);
		this.updateSelection(key, arr);
		const verb = i === -1 ? ui('select.added', 'Added') : ui('select.removed', 'Removed');
		showToast(verb + ': ' + (name || id), 'info');
	}

	detailId(pathname) {
		return idOf(pathname);
	}

	readUrlToStore() {
		const gen = ++this.#readGen;
		clearTimeout(this.#mintTimer);
		this.#mintTimer = null;
		let token = '';
		try {
			token = currentUrl().searchParams.get('sel') || '';
		} catch {}
		this.store = freshStore();
		this.#dirty = false;
		this.#backup = null;
		if (!token) return Promise.resolve();
		const clearBad = () => {
			if (gen !== this.#readGen || this.#dirty) return;
			this.store = freshStore();
			try {
				const url = currentUrl();
				if (url.searchParams.has('sel')) {
					url.searchParams.delete('sel');
					replaceUrl(url);
				}
			} catch {}
		};
		if (token.startsWith(PREFIX)) {
			try {
				const payload = decodePayload(token);
				if (gen === this.#readGen && !this.#dirty) this.store = applyPayload(payload);
			} catch {
				clearBad();
			}
			return Promise.resolve();
		}
		// Legacy/foreign token: let the backend decode it (supports s2. gzip).
		return getJSON('/api/selection-resolve?sel=' + encodeURIComponent(token))
			.then((p) => {
				if (gen === this.#readGen && !this.#dirty) this.store = applyPayload(p);
			})
			.catch(clearBad);
	}

	syncFromUrl() {
		let token = '';
		try {
			token = currentUrl().searchParams.get('sel') || '';
		} catch {}
		if (!token || token === this.#lastMinted) return Promise.resolve();
		this.#lastMinted = '';
		return this.readUrlToStore();
	}

	showUrl(exit) {
		const url = currentUrl();
		if (exit) {
			url.searchParams.delete('show_selected');
			if (!this.hasSelection()) url.searchParams.delete('sel');
		} else if (url.pathname === '/formulas' || url.pathname === '/quantities') {
			url.searchParams.set('show_selected', '1');
		} else {
			url.pathname = this.getF().length ? '/formulas' : '/quantities';
			url.search =
				'?sel=' +
				encodeURIComponent(url.searchParams.get('sel') || '') +
				'&show_selected=1';
		}
		const qs = url.searchParams.toString();
		navigateTo(url.pathname + (qs ? '?' + qs : ''));
	}

	onShowToggle() {
		if (!this.selectMode) return;
		if (this.isShowOnly()) {
			this.showUrl(true);
			return;
		}
		if (!this.hasSelection()) return;
		this.ensureUrlSynced((ok) => {
			if (!ok) return;
			let sel = '';
			try {
				sel = currentUrl().searchParams.get('sel') || '';
			} catch {}
			if (!sel) {
				showToast(ui('print.share_failed', 'Could not share selection'), 'error');
				return;
			}
			this.showUrl(false);
		});
	}

	listView(pathname) {
		return pathname === '/formulas' || pathname === '/quantities'
			? pathname.slice(1)
			: null;
	}

	ensureFilteredIds(view, after) {
		const url = currentUrl();
		for (const k of ['page', 'per_page', 'sort', 'sel', 'show_selected']) {
			url.searchParams.delete(k);
		}
		url.searchParams.set('view', view);
		const key = view + '?' + url.searchParams.toString();
		if (this.#filterCache.has(key)) {
			after?.(this.#filterCache.get(key));
			return;
		}
		getJSON('/api/filter-ids?' + url.searchParams.toString())
			.then((data) => {
				const ids = ((data && data.ids) || []).filter((id) => ID_RE.test(id));
				this.#filterCache.set(key, ids);
				after?.(ids);
			})
			.catch(() => {});
	}

	onSelectAll(pathname) {
		const view = this.listView(pathname);
		if (!view || !this.selectMode) return;
		const key = view === 'formulas' ? 'selected_formulas' : 'selected_quantities';
		const cur = key === 'selected_formulas' ? this.getF() : this.getQ();
		if (cur.length) {
			this.updateSelection(key, []);
			showToast(ui('select.removed', 'Removed') + ': ' + cur.length, 'info');
			return;
		}
		this.ensureFilteredIds(view, (ids) => {
			if (!ids.length) return;
			const now = key === 'selected_formulas' ? this.getF() : this.getQ();
			const add = ids.filter((id) => now.indexOf(id) === -1);
			if (add.length) this.packSelectAll(key, now, add);
		});
	}

	/** Bulk add packs the largest prefix that fits the share-link budget. */
	packSelectAll(key, cur, add) {
		const isF = key === 'selected_formulas';
		const total = add.length;
		const attempt = (count) => {
			const p = this.selectionPayload();
			const ids = cur.concat(add.slice(0, count));
			if (isF) p.f = ids;
			else p.q = ids;
			try {
				return { ids, token: encodePayload(p) };
			} catch {
				return null;
			}
		};
		const apply = ({ ids, token }) => {
			if (isF) this.store.selF = ids;
			else this.store.selQ = ids;
			this.#adopt(token);
		};
		const all = attempt(total);
		if (all) {
			apply(all);
			showToast(ui('select.added', 'Added') + ': ' + total, 'info');
			return;
		}
		let lo = 0;
		let hi = total;
		let best = null;
		while (hi - lo > 1) {
			const mid = (lo + hi) >> 1;
			const found = attempt(mid);
			if (found) {
				lo = mid;
				best = found;
			} else {
				hi = mid;
			}
		}
		if (!best) {
			showToast(ui('print.link_full', 'Share link is full'), 'error');
			return;
		}
		apply(best);
		showToast(
			ui('print.added_partial', 'Added {kept} of {total}')
				.replace('{kept}', lo)
				.replace('{total}', total),
			'info'
		);
	}

	onContextSelect(pathname) {
		const d = idOf(pathname);
		if (d && ID_RE.test(d.id)) this.toggleId(d.kind, d.id, this.itemName(d.id, null));
		else this.onSelectAll(pathname);
	}

	#triple(kind) {
		const s = this.store;
		return kind === 'f' ? [s.f, s.cf, s.off] : [s.q, s.cq, s.qoff];
	}

	placeSnap(snaps, customs, off, kind, id, snap) {
		const sel = kind === 'f' ? this.getF() : this.getQ();
		if (sel.indexOf(id) !== -1) {
			snaps[id] = snap;
		} else {
			for (let i = customs.length - 1; i >= 0; i--) {
				if (!customs[i] || customs[i].i === id) customs.splice(i, 1);
			}
			customs.push({ i: id, ...snap });
		}
		delete off[id];
	}

	dropSnap(snaps, customs, off, id) {
		delete snaps[id];
		delete off[id];
		for (let i = customs.length - 1; i >= 0; i--) {
			if (customs[i] && customs[i].i === id) customs.splice(i, 1);
		}
	}

	dropSnapshot(kind, id) {
		const [snaps, customs, off] = this.#triple(kind);
		this.dropSnap(snaps, customs, off, id);
	}

	payloadWithSnap(kind, id, snap, oldId) {
		const p = this.selectionPayload();
		const [snaps, customs, off] =
			kind === 'f' ? [p.fo, p.cf, p.off] : [p.qo, p.cq, p.qoff];
		this.placeSnap(snaps, customs, off, kind, id, snap);
		if (oldId && oldId !== id) this.dropSnap(snaps, customs, off, oldId);
		return p;
	}

	applySnapWithMint(kind, id, snap, oldId) {
		let token;
		try {
			token = encodePayload(this.payloadWithSnap(kind, id, snap, oldId));
		} catch (err) {
			showToast(ui('print.too_large', 'Selection too large'), 'error');
			return Promise.reject(err);
		}
		const [snaps, customs, off] = this.#triple(kind);
		this.placeSnap(snaps, customs, off, kind, id, snap);
		if (oldId && oldId !== id) this.dropSnapshot(kind, oldId);
		this.#adopt(token);
		showToast(ui('print.custom_added', 'Added custom') + ': ' + id, 'info');
		return Promise.resolve();
	}

	/** Toggle a print-dialog checkbox row (kind 'f'|'q'). */
	setPrintChecked(kind, pid, checked) {
		const f = kind === 'f';
		if (f ? this.isCustomF(pid) : this.isCustomQ(pid)) {
			const off = f ? this.store.off : this.store.qoff;
			this.commit(() => {
				if (checked) delete off[pid];
				else off[pid] = 1;
			});
			return;
		}
		const key = f ? 'selected_formulas' : 'selected_quantities';
		const cur = f ? this.getF() : this.getQ();
		if (checked) {
			if (cur.indexOf(pid) === -1) this.updateSelection(key, cur.concat([pid]));
		} else {
			this.updateSelection(key, cur.filter((x) => x !== pid));
		}
	}

	copyShareLink() {
		if (!this.hasSelection()) {
			showToast(ui('print.empty', 'Nothing selected'), 'error');
			return;
		}
		this.ensureUrlSynced((ok) => {
			if (!ok) return;
			const link = window.location.href;
			const done = (ok2) =>
				showToast(
					ok2
						? ui('print.share_copied', 'Link copied')
						: ui('print.share_failed', 'Copy failed'),
					ok2 ? 'success' : 'error'
				);
			if (navigator.clipboard && navigator.clipboard.writeText) {
				navigator.clipboard.writeText(link).then(
					() => done(true),
					() => done(false)
				);
				return;
			}
			const ta = document.createElement('textarea');
			ta.value = link;
			document.body.appendChild(ta);
			try {
				ta.select();
				done(document.execCommand('copy'));
			} catch {
				done(false);
			}
			document.body.removeChild(ta);
		});
	}
}

/** Build a detail/link URL that preserves the current `sel` token. */
export function withSel(href) {
	const url = currentUrl();
	const sel = url.searchParams.get('sel');
	if (!sel) return href;
	const u = new URL(href, url.origin);
	u.searchParams.set('sel', sel);
	return u.pathname + u.search;
}

export const selection = new SelectionStore();
