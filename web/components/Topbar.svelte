<script>
	import { goto } from '$app/navigation';
	import { page } from '$app/state';
	import {
		ui,
		bootstrap,
		getJSON,
		reloadWithCookie,
		setExportFormatCookie,
		storedTheme,
		storedColorscheme,
		colorschemeOptions,
		setTheme,
		setColorscheme
	} from '$lib/core.svelte.js';
	import { selection, ID_RE } from '$lib/selection.svelte.js';
	import { shell } from '$lib/filters.svelte.js';
	import { openShortcuts } from '$lib/shortcuts.svelte.js';
	import { openPrintDialog } from '$lib/print.svelte.js';
	import Icon from './Icon.svelte';
	import CSelect from './CSelect.svelte';

	const TOPBAR_BTN = [
		'topbar-btn focus-ring inline-flex h-8 w-8 shrink-0 cursor-pointer',
		'items-center justify-center rounded-md border-0 bg-transparent leading-none',
		'text-text transition-colors duration-[120ms] hover:bg-bg-secondary'
	].join(' ');
	const LOGO_CLASS = [
		'topbar-logo flex min-w-0 shrink items-center gap-2 text-[1.1rem] font-bold',
		'text-text hover:no-underline [&_svg]:shrink-0 [&_svg]:[stroke:var(--accent)]'
	].join(' ');
	const SEARCH_WRAP = [
		'topbar-search topbar-search col-start-2 flex w-full min-w-0 max-w-full',
		'justify-center justify-self-center max-[767px]:hidden'
	].join(' ');
	const SEARCH_INPUT = [
		'min-w-0 flex-1 rounded-lg border border-border bg-bg-secondary py-[7px]',
		'pr-3 pl-9 text-lg text-text outline-none transition-colors duration-[120ms]',
		'focus:border-accent focus:bg-bg'
	].join(' ');
	const SEARCH_CANCEL = [
		'search-cancel absolute top-0 right-2 h-full cursor-pointer items-center',
		'rounded-sm border-0 bg-transparent p-1 text-text-secondary',
		'transition-colors duration-[120ms] hover:bg-bg-secondary'
	].join(' ');
	const SUGGESTIONS = [
		'search-suggestions absolute top-full right-0 left-0 z-[100] mt-1',
		'max-h-[300px] overflow-y-auto rounded-lg border border-border bg-bg shadow-lg open'
	].join(' ');
	const SUGGESTION = [
		'search-suggestion flex cursor-pointer items-center rounded-sm px-3 py-2',
		'text-md text-text transition-colors duration-[120ms] hover:bg-bg-secondary'
	].join(' ');
	const SETTINGS_MENU = [
		'dropdown-menu settings-menu open absolute top-full right-0 z-[200] mt-1',
		'w-[340px] max-w-[calc(100vw-24px)] rounded-lg border border-border',
		'bg-bg p-2 shadow-lg'
	].join(' ');
	const SETTINGS_ITEM = [
		'settings-item flex min-w-0 flex-wrap items-center justify-between gap-4',
		'rounded-sm px-3 py-2.5 text-md'
	].join(' ');
	const SETTINGS_LINK = [
		'settings-link inline-block cursor-pointer rounded-sm border border-border',
		'bg-bg px-3 py-1 text-md text-text no-underline transition-colors',
		'duration-[120ms] hover:bg-bg-secondary hover:no-underline'
	].join(' ');
	const LOGO_PATH_1 =
		'm 23.697796,126.32304 v -0.79388 c 0,-0.14612 -0.118459,-0.26458 ' +
		'-0.264583,-0.26458 h -3.042708 c -0.109008,0 -0.171234,0.12445 ' +
		'-0.105834,0.21166 l 1.190625,1.5875 c 0.141111,0.18815 ' +
		'0.141111,0.44685 0,0.635 l -1.190625,1.5875 c -0.06541,0.0872 ' +
		'-0.0032,0.21167 0.105834,0.21167 h 4.703353 c 0.146124,0 ' +
		'0.330686,-0.17742 0.418345,-0.2943 l 0.72975,-0.97301';
	const LOGO_PATH_2 =
		'm 23.043601,126.58736 a 0.23714349,0.2371317 0 0 0 -0.225879,0.1731 ' +
		'l -0.295836,1.07184 a 0.23714349,0.2371317 0 0 0 0.225286,0.29642 ' +
		'h 1.897148 a 0.23714349,0.2371317 0 0 0 0.228251,-0.30116 ' +
		'l -0.299394,-1.06236 a 0.23714349,0.2371317 0 0 0 -0.227658,-0.17784 z';

	const d = $derived(bootstrap());
	const theme = $derived(storedTheme());
	const cs = $derived(storedColorscheme());
	const csOptions = $derived(
		colorschemeOptions().map((o) => ({ value: o.value, label: o.label }))
	);
	const opt = (value, label) => ({ value, label });
	const settingsSelects = $derived([
		{
			id: 'setting-theme',
			label: ui('settings.theme', 'Theme'),
			options: [
				opt('system', ui('settings.theme_system', 'System')),
				opt('light', ui('settings.theme_light', 'Light')),
				opt('dark', ui('settings.theme_dark', 'Dark'))
			],
			value: theme,
			change: setTheme
		},
		{
			id: 'setting-colorscheme',
			label: ui('settings.colorscheme', 'Colorscheme'),
			options: csOptions,
			value: cs,
			change: setColorscheme
		},
		{
			id: 'setting-lang',
			label: ui('settings.language', 'Language'),
			options: (d?.locales || []).map((l) => opt(l.code, l.name)),
			value: d?.locale || '',
			change: (v) => reloadWithCookie('sf_locale', v)
		},
		{
			id: 'setting-dim',
			label: ui('detail.dimensions', 'Dimensions'),
			options: [
				opt('dim', ui('detail.dimensions', 'Dimensions')),
				opt('var', ui('detail.quantities', 'Quantities')),
				opt('unit', ui('detail.units', 'Units'))
			],
			value: d?.dim_mode || 'dim',
			change: (v) => reloadWithCookie('sf_dim_mode', v),
			divider: true
		},
		{
			id: 'setting-unit-system',
			label: ui('settings.system', 'System'),
			options: [
				opt('SI', ui('unit.system_si', 'SI')),
				opt('CGS', ui('unit.system_cgs', 'CGS')),
				opt('Imperial', ui('unit.system_imperial', 'Imperial'))
			],
			value: d?.unit_system || 'SI',
			change: (v) => reloadWithCookie('sf_unit_system', v)
		}
	]);

	let wrap;
	let inputEl;
	let suggestTimer;
	let blurTimer;
	let controller = null;
	let suggestOpen = $state(false);
	let suggestions = $state([]);
	let highlight = $state(-1);
	let query = $state('');
	const mode = $derived(selection.isSelectMode());
	const showOnly = $derived(selection.isShowOnly());
	const selF = $derived(selection.getF());
	const selQ = $derived(selection.getQ());
	const customN = $derived(selection.snapshotCount());
	const printTotal = $derived(selF.length + selQ.length + customN);
	const detail = $derived(selection.detailId(page.url.pathname));
	const onDetail = $derived(!!(detail && ID_RE.test(detail.id)));
	const contextHas = $derived(
		onDetail && ((detail.kind === 'formula' ? selF : selQ).indexOf(detail.id) !== -1)
	);
	const listView = $derived(
		page.url.pathname === '/formulas' || page.url.pathname === '/quantities'
			? page.url.pathname.slice(1)
			: null
	);
	const contextAny = $derived((listView === 'formulas' ? selF : selQ).length > 0);
	const contextTip = $derived(
		onDetail
			? ui(
					contextHas
						? detail.kind === 'formula'
							? 'tooltip.remove_this_formula'
							: 'tooltip.remove_this_quantity'
						: detail.kind === 'formula'
							? 'tooltip.add_this_formula'
							: 'tooltip.add_this_quantity',
					''
				)
			: ui(
					contextAny ? 'print.deselect_all' : 'print.add_all',
					contextAny ? 'Deselect all' : 'Add all'
				)
	);

	$effect(() => {
		const u = page.url;
		query = u.pathname === '/search' ? u.searchParams.get('q') || '' : '';
	});

	function fetchSuggestions(q) {
		if (!q) {
			suggestOpen = false;
			suggestions = [];
			highlight = -1;
			return;
		}
		if (controller) controller.abort();
		const ctrl = new AbortController();
		controller = ctrl;
		getJSON('/api/search-suggestions?q=' + encodeURIComponent(q), {
			signal: ctrl.signal
		})
			.then((data) => {
				if (ctrl.signal.aborted) return;
				suggestions = data.suggestions || [];
				suggestOpen = suggestions.length > 0;
				highlight = -1;
			})
			.catch((err) => {
				if (!err || err.name !== 'AbortError') {
					suggestOpen = false;
					suggestions = [];
				}
			});
	}

	function onInput(e) {
		query = e.target.value;
		clearTimeout(suggestTimer);
		clearTimeout(blurTimer);
		suggestTimer = setTimeout(() => fetchSuggestions(query.trim()), 150);
	}

	function onSearchFocus() {
		clearTimeout(blurTimer);
		if (query.trim()) fetchSuggestions(query.trim());
	}

	function onSearchBlur() {
		clearTimeout(blurTimer);
		blurTimer = setTimeout(() => (suggestOpen = false), 200);
	}

	function moveHighlight(dir) {
		highlight =
			dir > 0
				? Math.min(highlight + 1, suggestions.length - 1)
				: Math.max(highlight - 1, -1);
	}

	function goSuggestion(s) {
		suggestOpen = false;
		suggestions = [];
		query = s.heading;
		inputEl?.blur();
		goto('/' + s.kind + '/' + s.id);
	}

	function onSearchKey(e) {
		if (!suggestOpen || !suggestions.length) return;
		if (e.key === 'ArrowDown') {
			e.preventDefault();
			moveHighlight(1);
		} else if (e.key === 'ArrowUp') {
			e.preventDefault();
			moveHighlight(-1);
		} else if (e.key === 'Enter' && highlight >= 0) {
			e.preventDefault();
			goSuggestion(suggestions[highlight]);
		}
	}

	function submitSearch(e) {
		e.preventDefault();
		suggestOpen = false;
		inputEl?.blur();
		const q = query.trim();
		goto(q ? '/search?q=' + encodeURIComponent(q) : '/search');
	}

	function exitSearchAction() {
		const url = page.url;
		if (url.searchParams.has('q')) {
			const clean = new URL(url.href);
			clean.searchParams.delete('q');
			const qs = clean.searchParams.toString();
			goto(clean.pathname + (qs ? '?' + qs : ''), {
				replaceState: url.pathname !== '/search'
			});
		}
		shell.exitSearch(true);
	}

	function onContextSelect() {
		selection.onContextSelect(page.url.pathname);
	}

	$effect(() => () => {
		clearTimeout(suggestTimer);
		clearTimeout(blurTimer);
		controller?.abort();
	});
</script>

<div
	class="topbar relative z-[100] grid h-[52px] shrink-0 grid-cols-3 items-center gap-2 border-b border-border bg-bg px-3"
	class:expand-search={shell.searchOpen}
>
	<div class="topbar-left col-start-1 flex min-w-0 max-w-full items-center gap-2 justify-self-start">
		<button
			class="{TOPBAR_BTN} max-[767px]:hidden"
			onclick={() => shell.toggleSidebar('left')}
			title={ui('tooltip.toggle_sidebar', 'Toggle sidebar')}
			aria-label={ui('tooltip.toggle_sidebar', 'Toggle sidebar')}
		>
			<Icon name={shell.leftOpen ? 'panel-left-close' : 'panel-left-open'} size={18} />
		</button>
		<a
			href="/"
			class={LOGO_CLASS}
		>
			<svg
				width="32"
				height="32"
				viewBox="0 0 8.2 4.76"
				xmlns="http://www.w3.org/2000/svg"
				fill="none"
				stroke-width="0.529"
			>
				<g transform="translate(-20.000001,-125)">
					<path
						d={LOGO_PATH_1}
					/>
					<path
						d={LOGO_PATH_2}
					/>
					<circle cx="26.879168" cy="127.3811" r="1.0583333" />
				</g>
			</svg>
			<span class="logo-text overflow-hidden text-ellipsis whitespace-nowrap">Scifind</span>
		</a>
	</div>

	<div class={SEARCH_WRAP}>
		<form onsubmit={submitSearch} action="/search" method="get" class="mx-auto w-full min-w-0 max-w-[450px]">
			<div class="search-input-wrap relative flex items-center" class:has-text={query.length > 0}>
				<span class="search-icon pointer-events-none absolute top-0 left-2.5 flex h-full items-center text-text-secondary">
					<Icon name="search" size={16} />
				</span>
				<input
					type="text"
					name="q"
					class={SEARCH_INPUT}
					placeholder={ui('search.placeholder', 'Search')}
					autocomplete="off"
					aria-label={ui('search.placeholder', 'Search')}
					oninput={onInput}
					onkeydown={onSearchKey}
					onblur={onSearchBlur}
					onfocus={onSearchFocus}
					bind:this={inputEl}
					bind:value={query}
				/>
				<button
					type="button"
					class="{SEARCH_CANCEL} {query.length > 0 ? 'flex' : 'hidden'}"
					aria-label={ui('tooltip.cancel_search', 'Cancel search')}
					onclick={exitSearchAction}
				>
					<Icon name="x" size={16} />
				</button>
				{#if suggestOpen && suggestions.length}
					<div
						class={SUGGESTIONS}
						id="search-suggestions"
					>
						{#each suggestions as s, i (s.kind + '/' + s.id)}
							<div
								class="{SUGGESTION}{highlight === i
									? ' highlighted bg-bg-secondary'
									: ''}"
								tabindex="-1"
								role="button"
								onclick={() => goSuggestion(s)}
								onkeydown={(e) => {
									if (e.key === 'Enter' || e.key === ' ') goSuggestion(s);
								}}
							>
								<span>{s.heading}</span><span class="ss-kind ml-auto pl-3 text-xs text-text-secondary">{s.kind}</span>
							</div>
						{/each}
					</div>
				{/if}
			</div>
		</form>
	</div>

	<div class="topbar-right col-start-3 flex min-w-0 max-w-full items-center gap-1 justify-self-end">
		<button
			class="{TOPBAR_BTN} disabled:opacity-35 {mode ? '' : 'hidden'}"
			id="share-btn"
			disabled={printTotal === 0}
			title={ui('print.share_link', 'Share link')}
			aria-label={ui('print.share_link', 'Share link')}
			onclick={() => selection.copyShareLink()}
		>
			<Icon name="share-2" size={18} />
		</button>

		<button
			class="{TOPBAR_BTN} disabled:opacity-35 {mode ? '' : 'hidden'}"
			id="show-selected-toggle"
			disabled={printTotal === 0}
			aria-pressed={showOnly}
			title={showOnly ? ui('tooltip.show_all', 'Show all') : ui('tooltip.show_selected', 'Show selected')}
			aria-label={showOnly ? ui('tooltip.show_all', 'Show all') : ui('tooltip.show_selected', 'Show selected')}
			onclick={() => selection.onShowToggle()}
		>
			<Icon name={showOnly ? 'eye-off' : 'eye'} size={18} />
		</button>

		{#if mode && (onDetail || listView)}
			<button
				class="{TOPBAR_BTN}"
				class:active={onDetail ? contextHas : contextAny}
				id="context-select-btn"
				aria-pressed={onDetail ? contextHas : contextAny}
				title={contextTip}
				aria-label={contextTip}
				onclick={onContextSelect}
			>
				<Icon
					name={onDetail ? (contextHas ? 'bookmark-check' : 'bookmark-plus') : 'check-check'}
					size={18}
				/>
			</button>
		{/if}

		<button
			class="{TOPBAR_BTN} disabled:opacity-35 {!mode && !customN ? 'hidden' : ''}"
			id="print-btn"
			disabled={printTotal === 0}
			title={ui('tooltip.print_list', 'Print list')}
			aria-label={ui('tooltip.print_list', 'Print list')}
			onclick={() => openPrintDialog()}
		>
			<Icon name="printer" size={18} />
		</button>

		<button
			class="{TOPBAR_BTN} {mode ? 'active text-accent' : ''}"
			id="select-toggle"
			aria-pressed={mode}
			title={ui('tooltip.select_mode', 'Select')}
			aria-label={ui('tooltip.select_mode', 'Select')}
			onclick={() => selection.setSelectMode(!mode)}
		>
			<Icon name="list-checks" size={18} />
		</button>

		<div class="settings-wrap relative" bind:this={wrap}>
			<button
				class="{TOPBAR_BTN}"
				title={ui('tooltip.settings', 'Settings')}
				aria-label={ui('tooltip.settings', 'Settings')}
				onclick={(e) => {
					e.stopPropagation();
					shell.settingsOpen = !shell.settingsOpen;
				}}
			>
				<Icon name="settings" size={18} />
			</button>
			{#if shell.settingsOpen}
				<div
					class={SETTINGS_MENU}
					id="settings-menu"
				>
					{#each settingsSelects as s (s.id)}
						{#if s.divider}
							<div class="settings-divider my-1 h-px bg-border"></div>
						{/if}
						<div class={SETTINGS_ITEM}>
							<label class="min-w-0 flex-1 text-md" for={s.id}>{s.label}</label>
							<div class="settings-select min-w-0">
								<CSelect id={s.id} options={s.options} value={s.value} onchange={s.change} />
							</div>
						</div>
					{/each}
					<div class="settings-divider my-1 h-px bg-border"></div>
					<div class={SETTINGS_ITEM}>
						<span class="min-w-0 flex-1">{ui('settings.export', 'Export')}</span>
						<form method="get" action="/export" class="form-row flex min-w-0 flex-wrap items-center gap-2">
							<CSelect
								name="format"
								options={[
									{ value: 'csv', label: 'CSV' },
									{ value: 'xlsx', label: 'XLSX' },
									{ value: 'ods', label: 'ODS' },
									{ value: 'sql', label: 'SQL' }
								]}
								value={d?.export_format || 'csv'}
								onchange={(v) => setExportFormatCookie(v)}
							/>
							<button
								type="submit"
								class="cursor-pointer rounded-sm border border-border bg-bg px-3 py-1 text-md text-text hover:bg-bg-secondary"
							>
								{ui('settings.export_download', 'Download')}
							</button>
						</form>
					</div>
					<div class={SETTINGS_ITEM}>
						<span class="min-w-0 flex-1">{ui('settings.missing_formula', 'Missing formula?')}</span>
						<a
							href="/create"
							class={SETTINGS_LINK}
						>
							{ui('settings.create', 'Create')}
						</a>
					</div>
					<div class={SETTINGS_ITEM}>
						<label class="min-w-0 flex-1" for="setting-report">
							{ui('settings.found_bug', 'Found a bug?')}
						</label>
						<button
							id="setting-report"
							type="button"
							class="cursor-pointer rounded-sm border border-border bg-bg px-3 py-1 text-md text-text hover:bg-bg-secondary"
							onclick={() =>
								window.open('https://github.com/Creeperman3000/Scifind/issues/new', '_blank')}
						>
							{ui('settings.report_bug', 'Report bug')}
						</button>
					</div>
					<div class={SETTINGS_ITEM}>
						<span class="min-w-0 flex-1">{ui('tooltip.shortcuts', 'Keyboard shortcuts')}</span>
						<button
							type="button"
							class="cursor-pointer rounded-sm border border-border bg-bg px-3 py-1 text-md text-text hover:bg-bg-secondary"
							onclick={() => openShortcuts()}
						>
							{ui('shortcut.press', 'Press')} ?
						</button>
					</div>
				</div>
			{/if}
		</div>

		<button
			class="{TOPBAR_BTN} max-[767px]:hidden"
			onclick={() => shell.toggleSidebar('right')}
			title={ui('tooltip.toggle_tree', 'Toggle tree')}
			aria-label={ui('tooltip.toggle_tree', 'Toggle tree')}
		>
			<Icon name={shell.rightOpen ? 'panel-right-close' : 'panel-right-open'} size={18} />
		</button>
	</div>
</div>

<svelte:document
	onclick={(e) => {
		if (shell.settingsOpen && wrap && !wrap.contains(e.target)) shell.settingsOpen = false;
	}}
/>
