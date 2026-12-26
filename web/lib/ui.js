import { getJSON, showToast, ui } from '$lib/core.svelte.js';

export const descriptionParas = (text) =>
	String(text || '')
		.split('\n')
		.map((p) => p.trim())
		.filter(Boolean);

/** Wrap a plain-text identifier in \mathrm{...}; LaTeX passes through. */
export function wrapSymbolInLatex(symbol) {
	const s = String(symbol || '');
	const stripped = s.trim();
	const trailing = s && /\s$/.test(s) ? s.slice(-1) : '';
	if (!stripped || (stripped.startsWith('\\mathrm{') && stripped.endsWith('}'))) {
		return stripped + trailing;
	}
	return `\\mathrm{${stripped}}` + trailing;
}

/** Split an HTML fragment into text and inline-math ($...$) parts. */
export function htmlTexParts(html) {
	const out = [];
	const re = /\$([^$]+)\$/g;
	const text = html || '';
	let last = 0;
	let m;
	while ((m = re.exec(text))) {
		if (m.index > last) out.push({ tex: false, s: text.slice(last, m.index) });
		out.push({ tex: true, s: m[1] });
		last = m.index + m[0].length;
	}
	if (last < text.length) out.push({ tex: false, s: text.slice(last) });
	return out;
}

export function replayClass(el, cls) {
	if (!el) return;
	el.classList.remove(cls);
	void el.offsetWidth;
	el.classList.add(cls);
}

export function growTextarea(node) {
	if (!node) return;
	node.style.height = 'auto';
	node.style.height = node.scrollHeight + 'px';
}

export function autoGrow(node) {
	const grow = () => growTextarea(node);
	node.addEventListener('input', grow);
	grow();
	return {
		destroy() {
			node.removeEventListener('input', grow);
		}
	};
}

const pollers = Object.create(null);

/** Poll for a CDN global (katex, lucide) loaded by app.html; give up after ~6s. */
function pollGlobal(key, test, fn) {
	const p = (pollers[key] ||= { ready: false, waiters: [], timer: null });
	if (p.ready || test()) {
		p.ready = true;
		fn();
		return;
	}
	p.waiters.push(fn);
	if (p.timer) return;
	let tries = 0;
	p.timer = setInterval(() => {
		if (test()) {
			clearInterval(p.timer);
			p.timer = null;
			p.ready = true;
			p.waiters.splice(0).forEach((w) => w());
		} else if (++tries > 120) {
			clearInterval(p.timer);
			p.timer = null;
			p.waiters.length = 0;
		}
	}, 50);
}

export const onKatexReady = (fn) =>
	pollGlobal('katex', () => typeof window.katex !== 'undefined', fn);
export const KATEX_TRUST = (ctx) => ctx.command === '\\htmlClass';
export const katexMacros = () => window._KATEX_MACROS || {};
export const onLucideReady = (fn) =>
	pollGlobal('lucide', () => typeof window.lucide !== 'undefined', fn);

const toPascal = (name) =>
	String(name)
		.split('-')
		.filter(Boolean)
		.map((p) => p[0].toUpperCase() + p.slice(1))
		.join('');

export function createIconSvg(name, size) {
	const lucide = window.lucide;
	const node = lucide?.icons?.[toPascal(name)];
	if (!lucide?.icons || !lucide.createElement || !node) return null;
	const svg = lucide.createElement(node, { width: size, height: size });
	svg.setAttribute('class', 'lucide lucide-' + name);
	return svg;
}

function notifyCopy(ok, label, detail) {
	const base = ok ? ui('toast.copied', 'Copied') : ui('toast.copy_failed', 'Copy failed');
	showToast(
		base + (label ? ' ' + label : '') + (ok || !detail ? '' : ': ' + detail),
		ok ? 'success' : 'error'
	);
}

const finishCopy = (promise, label) =>
	promise.then(
		() => notifyCopy(true, label),
		(e) => notifyCopy(false, label, (e && e.message) || e)
	);

export function copyText(text, label) {
	if (!(navigator.clipboard && navigator.clipboard.writeText)) {
		notifyCopy(false, label, 'clipboard unavailable');
		return;
	}
	finishCopy(navigator.clipboard.writeText(text), label);
}

const copyPromise = (promise, label) => {
	if (promise && typeof promise.then === 'function') finishCopy(promise, label);
};

export function copySqlBlock(btn) {
	const pre = btn && btn.closest ? btn.closest('.sql-block')?.querySelector('pre') : null;
	if (pre && pre.textContent.trim()) copyText(pre.textContent, 'SQL');
}

const LABELS = { latex: 'LaTeX', unicode: 'Unicode', png: 'PNG', svg: 'SVG' };

export function copyFormula(fmt) {
	const tex = document.getElementById('formula-tex')?.textContent;
	if (tex == null) return;
	const label = LABELS[fmt];
	if (fmt === 'latex') return copyText(tex, label);
	if (fmt === 'unicode') {
		const pre = document.getElementById('formula-unicode');
		if (pre && pre.textContent) return copyText(pre.textContent, label);
		return copyPromise(
			getJSON('/api/latex2unicode?tex=' + encodeURIComponent(tex)).then((data) => {
				if (!data || typeof data.unicode !== 'string') throw new Error('no unicode');
				return navigator.clipboard.writeText(data.unicode);
			}),
			label
		);
	}
	if (fmt === 'png' || fmt === 'svg') {
		const url =
			'https://latex.codecogs.com/' +
			fmt +
			'.latex?' +
			encodeURIComponent((fmt === 'png' ? '\\dpi{3000}' : '') + tex);
		copyPromise(
			fetch(url)
				.then((r) => {
					if (!r.ok) throw new Error('request failed: ' + r.status);
					return r.blob();
				})
				.then((blob) =>
					navigator.clipboard.write([new ClipboardItem({ ['image/' + fmt]: blob })])
				),
			label
		);
	}
}
