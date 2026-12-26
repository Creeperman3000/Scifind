import { goto } from '$app/navigation';
import { page } from '$app/state';

async function requestJSON(url, opts, body) {
	const headers = {
		Accept: 'application/json',
		...(body === undefined ? {} : { 'Content-Type': 'application/json' }),
		...(opts && opts.headers)
	};
	const r = await fetch(url, {
		...opts,
		method: body === undefined ? undefined : 'POST',
		headers,
		body: body === undefined ? undefined : JSON.stringify(body)
	});
	if (r.ok) return r.json();
	let data = null;
	try {
		data = await r.json();
	} catch {}
	const err = new Error((data && data.error) || 'request failed: ' + r.status);
	err.status = r.status;
	err.data = data;
	throw err;
}

export const getJSON = (url, opts) => requestJSON(url, opts);
export const postJSON = (url, obj, opts) => requestJSON(url, opts, obj);
export const serverMessage = (err, fallback) => (err && err.message) || fallback;

/** Single navigation entry point for programmatic navigations. */
export const navigateTo = (url, opts = {}) => {
	const { force, ...gotoOpts } = opts;
	const target = new URL(url, window.location.href);
	if (
		!force &&
		target.pathname === window.location.pathname &&
		target.search === window.location.search
	) {
		return Promise.resolve();
	}
	return goto(url, { keepFocus: false, noScroll: false, ...gotoOpts });
};

// SvelteKit's page.url does not track history.replaceState, while the selection
// store rewrites ?sel= directly. Every URL read goes through currentUrl().
let override = $state(null);
export const currentUrl = () => new URL((override || page.url).href);
export const urlOverride = () => override;

export function replaceUrl(url) {
	history.replaceState(history.state, '', url.toString());
	override = new URL(url.toString());
}

export const resetUrlOverride = () => {
	override = null;
};

const boot = $state({ loaded: false, data: null });
let pendingBoot = null;

export const bootstrap = () => boot.data;
export const isBootstrapLoaded = () => boot.loaded;

export function ui(path, fallback) {
	let v = boot.data && boot.data.ui;
	for (const part of String(path).split('.')) {
		if (!v || typeof v !== 'object' || !(part in v)) return fallback;
		v = v[part];
	}
	return v == null ? fallback : v;
}

export function bootstrapReady() {
	if (boot.loaded) return Promise.resolve(boot.data);
	if (!pendingBoot) {
		pendingBoot = fetch('/api/bootstrap', { headers: { Accept: 'application/json' } })
			.then((r) => {
				if (!r.ok) throw new Error('bootstrap failed: ' + r.status);
				return r.json();
			})
			.then((data) => ((boot.data = data), (boot.loaded = true), data))
			.catch((err) => {
				pendingBoot = null;
				throw err;
			});
	}
	return pendingBoot;
}

export const dimensionSymbols = () => boot.data?.dimension_symbol_list || [];
export const dimSymbol = (dsym) => boot.data?.dim_symbols?.[dsym] || dsym;
export const dimQtyName = (dsym) => boot.data?.dim_qty_names?.[dsym] || '';
export const filterOpSymbol = (op) => boot.data?.filter_op_symbols?.[op] || op;

export function setExportFormatCookie(v) {
	document.cookie = 'sf_export_format=' + v + '; path=/; max-age=31536000';
}

export function reloadWithCookie(name, value) {
	document.cookie = name + '=' + value + '; path=/; max-age=31536000';
	window.location.reload();
}

const toastState = $state({ toasts: [] });
let toastSeq = 0;
export const toasts = () => toastState.toasts;
const toastTimers = new Map();

export function showToast(message, type) {
	const id = ++toastSeq;
	toastState.toasts.push({ id, kind: type || 'success', message: String(message) });
	toastTimers.set(
		id,
		setTimeout(() => dismissToast(id), 4000)
	);
}

export function dismissToast(id) {
	clearTimeout(toastTimers.get(id));
	toastTimers.delete(id);
	const i = toastState.toasts.findIndex((t) => t.id === id);
	if (i !== -1) toastState.toasts.splice(i, 1);
}

/** Non-selection overlays toggled by the shortcuts engine. */
export const overlays = $state({ formulaSql: false, createWizard: false });

/* ---- Appearance ---- */
const SCHEMES = [
	['default', 'Default', 'b'],
	['accessibility', 'Accessibility', 'b'],
	['amoled', 'AMOLED', 'b'],
	['catppuccin-frappe', 'Catppuccin Frappé', 'd', 'catppuccin-latte'],
	['catppuccin-macchiato', 'Catppuccin Macchiato', 'd', 'catppuccin-latte'],
	['catppuccin-mocha', 'Catppuccin Mocha', 'd', 'catppuccin-latte'],
	['catppuccin-latte', 'Catppuccin Latte', 'l', 'catppuccin-mocha'],
	['dracula', 'Dracula', 'd', 'dracula-alucard'],
	['dracula-alucard', 'AluCard', 'l', 'dracula'],
	['everforest', 'Everforest', 'd', 'everforest-light'],
	['everforest-light', 'Everforest', 'l', 'everforest'],
	['gruvbox', 'Gruvbox', 'd', 'gruvbox-light'],
	['gruvbox-light', 'Gruvbox', 'l', 'gruvbox'],
	['kanagawa-dragon', 'Kanagawa Dragon', 'd', 'kanagawa-lotus'],
	['kanagawa-wave', 'Kanagawa Wave', 'd', 'kanagawa-lotus'],
	['kanagawa-lotus', 'Kanagawa Lotus', 'l', 'kanagawa-wave'],
	['nord', 'Nord', 'd', 'nord-light'],
	['nord-light', 'Nord Light', 'l', 'nord'],
	['rose-pine', 'Rosé Pine', 'd', 'rose-pine-dawn'],
	['rose-pine-moon', 'Rosé Pine Moon', 'd', 'rose-pine-dawn'],
	['rose-pine-dawn', 'Rosé Pine Dawn', 'l', 'rose-pine'],
	['solarized', 'Solarized', 'd', 'solarized-light'],
	['solarized-light', 'Solarized', 'l', 'solarized'],
	['tokyo-night', 'Tokyo Night', 'd', 'tokyo-night-light'],
	['tokyo-night-light', 'Tokyo Night', 'l', 'tokyo-night']
];

const readStoredTheme = () => {
	try {
		const t = localStorage.getItem('sf-theme');
		return t === 'light' || t === 'dark' ? t : 'system';
	} catch {
		return 'system';
	}
};

const readStoredColorscheme = () => {
	try {
		return localStorage.getItem('sf-colorscheme') || 'default';
	} catch {
		return 'default';
	}
};

const appearance = $state({
	theme: readStoredTheme(),
	colorscheme: readStoredColorscheme(),
	systemDark:
		typeof window !== 'undefined' &&
		window.matchMedia('(prefers-color-scheme: dark)').matches
});

export const storedTheme = () => appearance.theme;
export const storedColorscheme = () => appearance.colorscheme;
export const prefersDark = () => window.matchMedia('(prefers-color-scheme: dark)').matches;

export function resolvedTheme() {
	return appearance.theme === 'system'
		? appearance.systemDark
			? 'dark'
			: 'light'
		: appearance.theme;
}

export function applyAppearance() {
	const theme = resolvedTheme();
	const root = document.documentElement;
	let cs = appearance.colorscheme;
	if (cs !== 'default') {
		const scheme = SCHEMES.find((s) => s[0] === cs);
		if (scheme && scheme[2] !== 'b' && scheme[2] !== theme[0]) {
			cs = scheme[3] || 'default';
			appearance.colorscheme = cs;
			try {
				if (cs === 'default') localStorage.removeItem('sf-colorscheme');
				else localStorage.setItem('sf-colorscheme', cs);
			} catch {}
		}
	}
	root.setAttribute('data-theme', theme);
	if (cs === 'default') root.removeAttribute('data-cs');
	else root.setAttribute('data-cs', cs);
}

export function colorschemeOptions() {
	const mode = resolvedTheme()[0];
	return SCHEMES.filter((s) => s[2] === 'b' || s[2] === mode).map(([value, label]) => ({
		value,
		label
	}));
}

export function setTheme(theme) {
	const next = theme === 'light' || theme === 'dark' ? theme : 'system';
	appearance.theme = next;
	try {
		if (next === 'system') localStorage.removeItem('sf-theme');
		else localStorage.setItem('sf-theme', next);
	} catch {}
	applyAppearance();
}

export function setColorscheme(cs) {
	appearance.colorscheme = cs;
	try {
		if (cs === 'default') localStorage.removeItem('sf-colorscheme');
		else localStorage.setItem('sf-colorscheme', cs);
	} catch {}
	applyAppearance();
}

export function watchAppearance() {
	const mq = window.matchMedia('(prefers-color-scheme: dark)');
	const sync = () => {
		appearance.systemDark = mq.matches;
		applyAppearance();
	};
	sync();
	mq.addEventListener('change', sync);
	return () => mq.removeEventListener('change', sync);
}
