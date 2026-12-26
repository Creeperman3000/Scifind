import { getJSON, postJSON, showToast, ui, bootstrap } from '$lib/core.svelte.js';
import { selection } from '$lib/selection.svelte.js';

const PAPERS_MM = {
	letter: [215.9, 279.4],
	legal: [215.9, 355.6],
	tabloid: [279.4, 431.8],
	a0: [841, 1189],
	a1: [594, 841],
	a2: [420, 594],
	a3: [297, 420],
	a4: [210, 297],
	a5: [148, 210],
	a6: [105, 148]
};

export const PAPER_NAMES = [
	'letter',
	'legal',
	'tabloid',
	'a0',
	'a1',
	'a2',
	'a3',
	'a4',
	'a5',
	'a6'
];

export const paperLabel = (p) =>
	p.startsWith('a') ? p.toUpperCase() : p.charAt(0).toUpperCase() + p.slice(1);

const clamp = (v, fb, lo, hi) => {
	v = parseInt(v, 10);
	return isNaN(v) ? fb : Math.min(hi, Math.max(lo, v));
};

const qtyEquation = (e) => {
	const u = e.unit_latex || '';
	return e.symbol && u ? e.symbol + '\\;(' + u + ')' : e.symbol || u || '';
};

const padCells = (cells, n) => {
	while (cells.length < n) cells.push(null);
	return cells;
};

function capKnown(map, max) {
	const keys = Object.keys(map);
	if (keys.length > max) {
		keys.slice(0, keys.length - max).forEach((k) => delete map[k]);
	}
}

export function printGeom(cols, rows, borders, paper) {
	const paperKey = PAPERS_MM[paper] ? paper : 'a4';
	const [pw, ph] = PAPERS_MM[paperKey];
	const textW = Math.max(10, pw - 20);
	const textH = Math.max(10, ph - 20);
	const c = clamp(cols, 4, 1, 32);
	const r = clamp(rows, 16, 1, 32);
	const ruleW = borders ? 0.15 * (c + 1) : 0;
	const ruleH = borders ? 0.15 * (r + 1) : 0;
	const tabsep = Math.max(
		0.8,
		Math.min(borders ? 2.0 : 4.0, (textW - ruleW - c * 3.0) / (2.0 * c))
	);
	const colW = Math.max(3.0, (textW - 2.0 * tabsep * c - ruleW) / c);
	return {
		paper: paperKey,
		pw,
		ph,
		textW,
		textH,
		left: Math.max(0, (pw - textW) / 2),
		top: Math.max(0, (ph - textH) / 2),
		cols: c,
		rows: r,
		tabsep,
		colW,
		cellH: Math.max(6.0, (textH - ruleH) / r)
	};
}

class PrintStore {
	open = $state(false);
	layout = $state('l2');
	cols = $state(4);
	rows = $state(16);
	borders = $state(true);
	paper = $state(null);
	ready = $state(false);
	data = $state(null);
	knownF = $state({});
	knownQ = $state({});
	showPreview = $state(false);
	edit = $state(null);
	dataVersion = $state(0);
	#loading = false;
	#pendingRefresh = false;
	#refreshGen = 0;

	async openDialog(unitSystem) {
		if (!selection.hasSelection()) {
			showToast(ui('print.empty', 'Nothing selected'), 'error');
			return;
		}
		if (!this.paper) this.paper = unitSystem === 'Imperial' ? 'letter' : 'a4';
		this.knownF = {};
		this.knownQ = {};
		this.showPreview = false;
		this.open = true;
		this.ready = false;
		this.data = null;
	}

	closeDialog() {
		this.open = false;
	}

	closeEdit() {
		this.edit = null;
	}

	openFormulaEditor(id) {
		if (!id) {
			this.edit = { kind: 'f', id: null, isNew: true, name: '', equation: '', variables: [] };
			return;
		}
		const snap = selection.store.f[id];
		if (snap && snap.e) {
			const cVars = [];
			(snap.t || []).forEach((tok, idx) => {
				if (tok && tok[0] === 'q') {
					cVars.push({
						key: tok[1] + '|' + (tok[4] || '') + '|' + (idx + 1),
						id: tok[1],
						alias: tok[4] || '',
						symbol: '',
						name: tok[1],
						symbol_overwrite: tok[2] || '',
						name_overwrite: tok[3] || ''
					});
				}
			});
			this.edit = {
				kind: 'f',
				id,
				isNew: false,
				name: snap.n || '',
				equation: snap.e,
				variables: cVars
			};
			return;
		}
		this.edit = { kind: 'f', id, isNew: false, name: '', equation: '', variables: [] };
		getJSON('/api/formula-tokens?id=' + encodeURIComponent(id))
			.then((data) => {
				if (!this.edit || this.edit.kind !== 'f' || this.edit.id !== id) return;
				this.edit = {
					...this.edit,
					name: data.name || '',
					equation: data.equation || '',
					variables: data.variables || []
				};
			})
			.catch((err) => {
				this.edit = null;
				showToast(
					err && err.message ? err.message : ui('print.custom_invalid', 'Invalid formula'),
					'error'
				);
			});
	}

	openQuantityEditor(id) {
		if (!id) {
			this.edit = { kind: 'q', id: null, isNew: true, name: '', symbol: '', unit: '' };
			return;
		}
		const snap = selection.store.q[id];
		if (snap) {
			this.edit = {
				kind: 'q',
				id,
				isNew: false,
				name: snap.n || '',
				symbol: snap.s || '',
				unit: snap.u || ''
			};
			return;
		}
		this.edit = { kind: 'q', id, isNew: false, name: '', symbol: '', unit: '' };
		getJSON('/api/quantity-fields?id=' + encodeURIComponent(id))
			.then((data) => {
				if (!this.edit || this.edit.kind !== 'q' || this.edit.id !== id) return;
				this.edit = {
					...this.edit,
					name: data.name || '',
					symbol: data.symbol || '',
					unit: data.unit || ''
				};
			})
			.catch((err) => {
				this.edit = null;
				showToast(
					err && err.message ? err.message : ui('print.custom_invalid', 'Invalid quantity'),
					'error'
				);
			});
	}

	removeEdit() {
		const e = this.edit;
		if (!e || !e.id) return;
		const wasCustom =
			e.kind === 'f' ? selection.isCustomF(e.id) : selection.isCustomQ(e.id);
		if (wasCustom) {
			if (e.kind === 'f') delete this.knownF[e.id];
			else delete this.knownQ[e.id];
		}
		this.closeEdit();
		selection.commit(() => selection.dropSnapshot(e.kind, e.id));
		showToast(ui('print.custom_removed', 'Removed'), 'info');
	}

	async refreshLists() {
		if (!this.open) return;
		if (this.#loading) {
			this.#pendingRefresh = true;
			return;
		}
		this.#loading = true;
		const gen = ++this.#refreshGen;
		const done = () => {
			this.#loading = false;
			if (this.#pendingRefresh) {
				this.#pendingRefresh = false;
				this.refreshLists();
			}
		};
		try {
			const data = await postJSON('/api/selection-preview', selection.selectionPayload());
			if (gen === this.#refreshGen) this.#applyData(data);
			done();
		} catch {
			done();
		}
	}

	#applyData(data) {
		this.data = data;
		const putQ = (entry) => {
			if (!this.knownQ[entry.id]) {
				this.knownQ[entry.id] = {
					id: entry.id,
					name: entry.name,
					symbol: entry.symbol
				};
			}
		};
		(data.formulas || []).forEach(
			(e) => (this.knownF[e.id] = { id: e.id, name: e.name })
		);
		(data.quantities || []).forEach(
			(e) => (this.knownQ[e.id] = { id: e.id, name: e.name, symbol: e.symbol })
		);
		(data.custom_quantities || []).forEach(putQ);
		(data.in_formula_new || []).forEach(putQ);
		capKnown(this.knownF, 5000);
		capKnown(this.knownQ, 5000);
		this.dataVersion++;
	}

	printItems() {
		const items = [];
		const fById = {};
		const qById = {};
		const customF = {};
		const customQ = {};
		if (this.data) {
			(this.data.formulas || []).forEach((x) => (fById[x.id] = x));
			(this.data.quantities || []).forEach((x) => (qById[x.id] = x));
			(this.data.custom_quantities || []).forEach((x) => {
				if (!qById[x.id]) qById[x.id] = x;
			});
		}
		selection.store.cf.forEach((c) => {
			if (c && c.i) customF[c.i] = c;
		});
		selection.store.cq.forEach((c) => {
			if (c && c.i) customQ[c.i] = c;
		});
		const pushF = (id) => {
			if (fById[id]) items.push({ equation: fById[id].latex || '', name: fById[id].name || id });
			else if (this.knownF[id]) items.push({ equation: '', name: this.knownF[id].name || id });
			else if (customF[id]) items.push({ equation: '', name: customF[id].n || id });
		};
		const pushQ = (id) => {
			if (qById[id]) {
				items.push({ equation: qtyEquation(qById[id]), name: qById[id].name || id });
			} else if (this.knownQ[id]) {
				items.push({ equation: '', name: this.knownQ[id].name || id });
			} else if (customQ[id]) {
				const cc = customQ[id];
				items.push({
					equation: qtyEquation({ symbol: cc.s || '', unit_latex: '' }),
					name: cc.n || id
				});
			}
		};
		const selF = selection.getF();
		const selQ = selection.getQ();
		selF.forEach((id) => {
			if (!selection.store.off[id]) pushF(id);
		});
		selection.store.cf.forEach((c) => {
			if (c && c.i && !selection.store.off[c.i] && selF.indexOf(c.i) === -1) {
				pushF(c.i);
			}
		});
		selQ.forEach((id) => {
			if (!selection.store.qoff[id]) pushQ(id);
		});
		selection.store.cq.forEach((c) => {
			if (c && c.i && !selection.store.qoff[c.i] && selQ.indexOf(c.i) === -1) {
				pushQ(c.i);
			}
		});
		return items;
	}

	printPageList(g, items, layout) {
		const per = g.cols * g.rows;
		const pages = [];
		for (let i = 0; i < items.length; i += per) {
			const chunk = items.slice(i, i + per);
			const eqCells = () => padCells(chunk.map((it) => ({ eq: it.equation })), per);
			if (layout === 'l3') {
				pages.push({ kind: 'eq', cells: eqCells() });
				const full = padCells(chunk.slice(), per);
				const back = [];
				for (let r = 0; r < g.rows; r++) {
					const row = full.slice(r * g.cols, (r + 1) * g.cols).reverse();
					for (const item of row) back.push(item ? { name: item.name } : null);
				}
				pages.push({ kind: 'name', cells: back });
			} else if (layout === 'l1') {
				pages.push({ kind: 'eq', cells: eqCells() });
			} else {
				pages.push({
					kind: 'both',
					cells: padCells(
						chunk.map((it) => ({ eq: it.equation, name: it.name })),
						per
					)
				});
			}
		}
		return pages;
	}
}

export const print = new PrintStore();
export { clamp };
export const openPrintDialog = () => print.openDialog(bootstrap()?.unit_system || 'SI');

export const PVIEW_CSS = `
.pview-page {
	position: relative;
	overflow: hidden;
	background: #fff;
	color: #000;
	font-size: 11pt;
	line-height: 1.25;
}
.pview-page, .pview-grid, .pcard { box-sizing: border-box; }
.pview-grid { position: absolute; display: grid; background: #fff; }
.pview-grid.bordered {
	gap: 0;
	border-top: max(0.11mm, 1px) solid #bfbfbf;
	border-left: max(0.11mm, 1px) solid #bfbfbf;
}
.pview-grid.bordered .pcard {
	border-right: max(0.11mm, 1px) solid #bfbfbf;
	border-bottom: max(0.11mm, 1px) solid #bfbfbf;
}
.pcard {
	background: #fff;
	color: #000;
	display: flex;
	flex-direction: column;
	align-items: center;
	justify-content: center;
	text-align: center;
	padding: 1mm;
	min-width: 0;
	min-height: 0;
	overflow: hidden;
}
.pcard-eq { max-width: 100%; font-size: 13.5pt; line-height: 1.25; flex-shrink: 0; }
.pcard-eq .katex-display { margin: 0; }
.pcard-eq .katex { white-space: nowrap; }
.pcard-name {
	font-size: 8.5pt;
	line-height: 1.3;
	overflow: hidden;
	overflow-wrap: anywhere;
	flex-shrink: 0;
	max-height: min(35%, 12mm);
	hyphens: auto;
	text-wrap: balance;
}
.pcard-name-back {
	font-size: var(--pcard-name-size, 8.5pt);
	max-height: none;
	line-height: 1.25;
	text-align: center;
}`;

const esc = (s) =>
	String(s).replace(/[&<>"']/g, (c) => ({
		'&': '&amp;',
		'<': '&lt;',
		'>': '&gt;',
		'"': '&quot;',
		"'": '&#39;'
	})[c]);

function buildPrintDocument(g, pagesHtml) {
	const css =
		`@page{size:${g.pw}mm ${g.ph}mm;margin:0}\n` +
		'html,body{margin:0;padding:0;background:#fff}\n' +
		'.pview-page{page-break-after:always;break-after:page}\n' +
		'.pview-page:last-child{page-break-after:auto;break-after:auto}\n' +
		PVIEW_CSS;
	const lang = esc(document.documentElement.lang || 'en');
	const title = esc(ui('print.title', 'Print'));
	const onload =
		'window.addEventListener("load",function(){function done(){' +
		'setTimeout(function(){window.print();},100);}' +
		'if(document.fonts&&document.fonts.ready){' +
		'Promise.race([document.fonts.ready,new Promise(function(r){' +
		'setTimeout(r,2500);})]).then(done);}else{done();}});';
	return (
		`<!DOCTYPE html><html lang="${lang}"><head><meta charset="utf-8">` +
		`<title>${title}</title>` +
		'<link rel="stylesheet" ' +
		'href="https://cdn.jsdelivr.net/npm/katex@0.17.0/dist/katex.min.css">' +
		`<style>${css}</style></head><body>${pagesHtml}` +
		'<script>' +
		onload +
		'</' +
		'script></body></html>'
	);
}

export function printNow() {
	if (!print.printItems().length) {
		showToast(ui('print.empty', 'Nothing selected'), 'error');
		return;
	}
	const pv = document.getElementById('print-preview');
	const pages = pv ? pv.querySelectorAll('.pview-page') : [];
	const g = printGeom(print.cols, print.rows, print.borders, print.paper || 'a4');
	let html = '';
	pages.forEach((pg) => (html += pg.outerHTML));
	if (!html) {
		showToast(ui('print.failed', 'Print failed'), 'error');
		return;
	}
	const w = window.open('', '_blank');
	if (!w) {
		showToast(ui('print.popup_blocked', 'Popup blocked'), 'error');
		return;
	}
	w.document.write(buildPrintDocument(g, html));
	w.document.close();
}
