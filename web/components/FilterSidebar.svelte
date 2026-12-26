<svelte:window onkeydown={qtyKeydown} />

<script>
	import {
		ui,
		dimensionSymbols,
		dimSymbol,
		dimQtyName,
		filterOpSymbol as opSymbol,
		currentUrl,
		navigateTo,
		getJSON
	} from '$lib/core.svelte.js';
	import {
		filterState,
		evalDimExpr,
		isOrMode,
		isFormulasView,
		stripParams
	} from '$lib/filters.svelte.js';
	import { replayClass } from '$lib/ui.js';
	import CSelect from './CSelect.svelte';
	import Icon from './Icon.svelte';
	import Katex from './Katex.svelte';

	const SORT_LABELS = ui('sort') || {};
	const OPS = ['eq', 'geq', 'leq'];
	const FILTER_BTN = [
		'filter-btn inline-flex cursor-pointer items-center justify-center',
		'rounded-sm border-0 bg-transparent p-0.5 leading-none text-text hover:bg-bg-secondary'
	].join(' ');
	const VIEW_TAB = [
		'view-tab flex flex-1 flex-col items-center justify-center gap-0.5 rounded-md',
		'border px-2 py-1.5 text-center text-sm no-underline hover:no-underline'
	].join(' ');
	const DIM_VAL = [
		'dim-val w-10 shrink-0 rounded-sm border border-border bg-bg p-1',
		'text-center font-[inherit] text-sm text-text focus:border-accent focus:outline-none'
	].join(' ');
	const QTY_RESULTS = [
		'qty-results absolute top-full right-0 left-0 z-[100] max-h-[200px]',
		'overflow-y-auto rounded-lg border border-border bg-bg shadow-lg'
	].join(' ');
	const QTY_CHIP = [
		'qty-chip inline-flex cursor-default items-center gap-1 rounded-xl bg-accent',
		'py-0.5 pr-1.5 pl-2 text-xs text-on-accent'
	].join(' ');
	const QTY_CHIP_X = [
		'qty-chip-x inline-flex cursor-pointer items-center px-0.5 font-bold',
		'text-inherit opacity-85 hover:opacity-100'
	].join(' ');

	function tabHref(view) {
		const url = new URL(currentUrl().href);
		url.pathname = '/' + view;
		stripParams(url.searchParams, ['page', 'per_page', 'q']);
		const qs = url.searchParams.toString();
		return '/' + view + (qs ? '?' + qs : '');
	}

	const currentView = $derived(
		currentUrl().pathname === '/search'
			? null
			: isFormulasView(currentUrl().pathname)
				? 'formulas'
				: 'quantities'
	);
	const modeOr = $derived({
		dim: isOrMode(currentUrl(), 'dim_mode'),
		qty: isOrMode(currentUrl(), 'qty_mode')
	});
	const baseOnly = $derived(currentUrl().searchParams.get('base_only') === '1');
	const dimFillState = $derived.by(() => {
		const resolved = dimensionSymbols().map((d) =>
			evalDimExpr((filterState.dims[d] || { val: '' }).val)
		);
		const dimSet = resolved.filter((r) => r !== null).length;
		return {
			allFilled: dimSet === resolved.length,
			hasZero: resolved.indexOf(0) !== -1,
			dimSet
		};
	});
	const isFormulas = $derived(
		!['/quantities', '/quantity/', '/unit/'].some(
			(p) => currentUrl().pathname.indexOf(p) !== -1
		)
	);
	const sortValue = $derived(filterState.sort.value || filterState.sort.default || '');
	const sortOptions = $derived(
		(filterState.sort.available || []).map((k) => ({
			value: k,
			label: SORT_LABELS[k] || k
		}))
	);

	let diffMin = $state(1);
	let diffMax = $state(10);
	let cancelDiffDrag = null;
	$effect(() => {
		void filterState.restoredVersion;
		diffMin = filterState.diffMin;
		diffMax = filterState.diffMax;
	});

	function syncDiffInputs() {
		if (diffMin > diffMax) {
			const t = diffMin;
			diffMin = diffMax;
			diffMax = t;
		}
	}

	const diffFillStyle = $derived.by(() => {
		const travel = '(100% - var(--thumb-size))';
		return (
			'left: calc(' +
			travel +
			' * ' +
			(diffMin - 1) / 9 +
			' + var(--thumb-size) / 2);width: calc(' +
			travel +
			' * ' +
			(diffMax - diffMin) / 9 +
			')'
		);
	});
	function onDiffInput(e) {
		const v = parseFloat(e.target.value);
		if (isNaN(v)) return;
		if (e.target.id === 'diff-min') diffMin = v;
		else if (e.target.id === 'diff-max') diffMax = v;
		syncDiffInputs();
	}

	function onDiffChange() {
		syncDiffInputs();
		filterState.diffMin = diffMin;
		filterState.diffMax = diffMax;
		filterState.apply();
	}

	function bindDiffPointer(e) {
		if (e.button !== 0) return;
		const wrap = e.currentTarget;
		const rect = wrap.getBoundingClientRect();
		const thumb = parseFloat(getComputedStyle(wrap).getPropertyValue('--thumb-size')) || 20;
		const toValue = (px) => {
			const usable = Math.max(rect.width - thumb, 1);
			return 1 + (9 * Math.max(0, Math.min(usable, px - thumb / 2))) / usable;
		};
		const value = toValue(e.clientX - rect.left);
		const target =
			Math.abs(value - diffMin) <= Math.abs(value - diffMax)
				? {
						el: document.getElementById('diff-min'),
						set: (v) => {
							diffMin = v;
							syncDiffInputs();
						}
					}
				: {
						el: document.getElementById('diff-max'),
						set: (v) => {
							diffMax = v;
							syncDiffInputs();
						}
					};
		target.set(value);
		target.el?.focus();
		const endDrag = () => {
			window.removeEventListener('pointermove', drag);
			window.removeEventListener('pointerup', drop);
			if (cancelDiffDrag === endDrag) cancelDiffDrag = null;
		};
		const drag = (ev) => target.set(toValue(ev.clientX - rect.left));
		const drop = () => {
			endDrag();
			onDiffChange();
		};
		cancelDiffDrag?.();
		cancelDiffDrag = endDrag;
		window.addEventListener('pointermove', drag);
		window.addEventListener('pointerup', drop);
		e.preventDefault();
	}

	let allQuantities = $state.raw([]);
	let qtyQuery = $state('');
	let qtyResultsOpen = $state(false);
	let qtyResults = $state.raw([]);
	let qtyFetchTimer = null;
	let qtyBlurTimer = null;
	$effect(() => {
		if (filterState.qty.length && !allQuantities.length) ensureQuantities();
	});

	function ensureQuantities(cb) {
		if (allQuantities.length) {
			if (cb) cb();
			return;
		}
		getJSON('/api/quantities-filter')
			.then((data) => {
				if (data && data.quantities) allQuantities = data.quantities;
				if (cb) cb();
			})
			.catch(() => cb && cb());
	}

	function qtyMatches(q) {
		const needle = (q || '').toLowerCase().trim();
		return allQuantities
			.filter(
				(item) =>
					!needle ||
					['name', 'symbol', 'id'].some(
						(k) => String(item[k] || '').toLowerCase().indexOf(needle) !== -1
					)
			)
			.slice(0, 30);
	}

	function renderQtyResults(query) {
		ensureQuantities(() => {
			const matches = qtyMatches(query);
			qtyResults = matches;
			qtyResultsOpen = matches.length > 0;
		});
	}

	function onQtyInput() {
		clearTimeout(qtyFetchTimer);
		const v = qtyQuery;
		qtyFetchTimer = setTimeout(() => renderQtyResults(v), 120);
	}

	function onQtyFocus() {
		clearTimeout(qtyBlurTimer);
		if (qtyQuery.trim()) renderQtyResults(qtyQuery);
	}

	function onQtyBlur() {
		qtyBlurTimer = setTimeout(() => {
			qtyBlurTimer = null;
			const active = document.activeElement;
			if (active && active.classList && active.classList.contains('qty-result')) return;
			qtyResultsOpen = false;
		}, 200);
	}

	$effect(() => () => {
		cancelDiffDrag?.();
		clearTimeout(qtyFetchTimer);
		clearTimeout(qtyBlurTimer);
	});

	function qtyKeydown(e) {
		const items = document.querySelectorAll('#qty-results .qty-result');
		if (!qtyResultsOpen || !items.length || !['ArrowDown', 'ArrowUp', 'Enter'].includes(e.key)) {
			return;
		}
		const input = document.getElementById('qty-search');
		const results = document.getElementById('qty-results');
		if (
			!input ||
			(!input.contains(document.activeElement) && !results?.contains(document.activeElement))
		) {
			return;
		}
		let idx = Array.prototype.indexOf.call(items, document.activeElement);
		if (idx < 0 && document.activeElement === input) idx = -1;
		e.preventDefault();
		if (e.key === 'ArrowDown') (items[idx + 1] || items[0]).focus();
		else if (e.key === 'ArrowUp') (idx > 0 ? items[idx - 1] : input || items[items.length - 1]).focus();
		else if (idx >= 0) items[idx].click();
	}

	function addQty(id) {
		filterState.addQty(id);
		qtyQuery = '';
		qtyResultsOpen = false;
	}

	function removeQty(id) {
		filterState.removeQty(id);
	}

	let dimAreaEl;
	let hideDimNames = $state(false);
	const HYSTERESIS_PX = 8;

	function naturalWidth(name) {
		const prev = name.getAttribute('style') || '';
		Object.assign(name.style, {
			position: 'absolute',
			visibility: 'hidden',
			display: 'block',
			whiteSpace: 'nowrap',
			flex: '0 0 auto'
		});
		const w = name.offsetWidth;
		name.setAttribute('style', prev);
		return w;
	}

	function updateDimNameFits() {
		if (!dimAreaEl) return;
		const rows = dimAreaEl.querySelectorAll('.filter-dim-row');
		if (!rows.length) return;
		let anyOverflow = false;
		let minSlack = Infinity;
		rows.forEach((row) => {
			const name = row.querySelector('.dim-name');
			if (!name) return;
			let fixed = 0;
			row.querySelectorAll(':scope > *').forEach((el) => {
				if (el !== name) fixed += el.getBoundingClientRect().width;
			});
			const style = getComputedStyle(row);
			fixed += (parseFloat(style.columnGap || style.gap) || 0) * (row.children.length - 1);
			const slack = row.clientWidth - fixed - naturalWidth(name);
			if (slack < 0) anyOverflow = true;
			if (slack < minSlack) minSlack = slack;
		});
		hideDimNames = hideDimNames ? !(minSlack >= HYSTERESIS_PX) : anyOverflow;
	}

	$effect(() => {
		void filterState.restoredVersion;
		void filterState.dims;
		void dimensionSymbols();
		const raf = requestAnimationFrame(() => updateDimNameFits());
		return () => cancelAnimationFrame(raf);
	});

	$effect(() => {
		if (!dimAreaEl) return;
		const inner = dimAreaEl.closest('.sidebar-inner') || dimAreaEl;
		let raf = 0;
		let timer = null;
		let last = 0;
		const run = () => {
			raf = 0;
			timer = null;
			last = Date.now();
			updateDimNameFits();
		};
		const schedule = () => {
			if (raf || timer !== null) return;
			const wait = 150 - (Date.now() - last);
			if (wait > 0) timer = setTimeout(run, wait);
			else raf = requestAnimationFrame(run);
		};
		const ro = new ResizeObserver(schedule);
		ro.observe(inner);
		return () => {
			ro.disconnect();
			cancelAnimationFrame(raf);
			clearTimeout(timer);
		};
	});

	function toggleMode(name) {
		const url = new URL(currentUrl().href);
		if (modeOr[name === 'dim_mode' ? 'dim' : 'qty'] === true) url.searchParams.delete(name);
		else url.searchParams.set(name, 'or');
		const qs = url.searchParams.toString();
		navigateTo(url.pathname + (qs ? '?' + qs : ''));
	}

	function toggleBaseQty() {
		const url = new URL(currentUrl().href);
		if (baseOnly) url.searchParams.delete('base_only');
		else url.searchParams.set('base_only', '1');
		const qs = url.searchParams.toString();
		navigateTo(url.pathname + (qs ? '?' + qs : ''));
	}

	const dimsList = $derived(
		dimensionSymbols().map((d) => ({
			d,
			sym: dimSymbol(d),
			name: dimQtyName(d),
			entry: filterState.dims[d] || { op: 'eq', val: '' }
		}))
	);

	function dimInput(e, d) {
		filterState.setDim(d, { val: e.target.value });
	}

	function dimChange(e, d) {
		e.preventDefault();
		const resolved = evalDimExpr(filterState.dims[d].val);
		if (
			resolved !== null &&
			String(filterState.dims[d].val).trim() !== String(resolved)
		) {
			filterState.setDim(d, { val: String(resolved) });
		}
		filterState.apply();
	}

	function fillDimZeros() {
		const st = dimFillState;
		const next = { ...filterState.dims };
		for (const d of dimensionSymbols()) {
			const cur = next[d] || { op: 'eq', val: '' };
			const resolved = evalDimExpr(cur.val);
			if (st.allFilled && st.hasZero) {
				if (resolved === 0) next[d] = { ...cur, val: '' };
			} else if (resolved === null) {
				next[d] = { ...cur, val: '0' };
			}
		}
		filterState.dims = next;
		filterState.apply();
	}
</script>

<div class="view-tabs mb-3 flex gap-1">
	<a
		class="{VIEW_TAB} {currentView === 'formulas'
			? 'active border-accent bg-accent text-on-accent'
			: 'border-border bg-bg text-text'}"
		href={tabHref('formulas')}
	>
		<Icon name="sigma" size={14} />
		{ui('nav.formulas', 'Formulas')}
	</a>
	<a
		class="{VIEW_TAB} {currentView === 'quantities'
			? 'active border-accent bg-accent text-on-accent'
			: 'border-border bg-bg text-text'}"
		href={tabHref('quantities')}
	>
		<Icon name="weight" size={14} />
		{ui('nav.quantities', 'Quantities')}
	</a>
</div>

<div id="dim-filter-area" bind:this={dimAreaEl}>
	<div class="section-label-row my-3 mb-1.5 flex flex-wrap items-center justify-between gap-1">
		<div class="section-label m-0 text-xs tracking-[0.05em] text-text-secondary">
			{ui('filter.dimension', 'Dimension')}
		</div>
		<div class="filter-buttons flex flex-wrap justify-end">
			{#if dimFillState.dimSet >= 2}
				<button
					class="{FILTER_BTN} focus-ring{modeOr.dim ? ' active text-accent' : ''}"
					id="dim-mode-toggle"
					type="button"
					title={ui(
						modeOr.dim ? 'filter.dim_mode_or' : 'filter.dim_mode_and',
						'Dimension AND/OR'
					)}
					onclick={() => toggleMode('dim_mode')}
				>
					<Icon name={modeOr.dim ? 'squares-unite' : 'squares-intersect'} size={16} />
				</button>
			{/if}
			<button
				class="{FILTER_BTN} focus-ring{isFormulas
					? ' pointer-events-none opacity-35'
					: ''}{baseOnly ? ' active text-accent' : ''}"
				id="dim-base-qty"
				type="button"
				title={ui('detail.base_quantities', 'Base quantities')}
				onclick={toggleBaseQty}
				onpointerdown={(e) => replayClass(e.currentTarget, 'icon-play')}
			>
				<Icon name="ruler" size={16} />
			</button>
			<button
				class="{FILTER_BTN} focus-ring{dimFillState.allFilled && dimFillState.hasZero
					? ' active text-accent'
					: ''}{dimFillState.allFilled && !dimFillState.hasZero
					? ' pointer-events-none opacity-35'
					: ''}"
				id="dim-fill-zeros"
				type="button"
				title={ui('filter.fill_zeros', 'Set empty dimension fields to 0')}
				onclick={fillDimZeros}
				onpointerdown={(e) => replayClass(e.currentTarget, 'icon-play')}
			>
				<Icon name="paint-bucket" size={16} />
			</button>
			<button
				class="{FILTER_BTN} focus-ring{!dimFillState.dimSet
					? ' pointer-events-none opacity-35'
					: ''}"
				id="dim-reset"
				type="button"
				title={ui('filter.clear_dims', 'Clear dimensions')}
				onclick={() => filterState.resetDims()}
				onpointerdown={(e) => replayClass(e.currentTarget, 'icon-play')}
			>
				<Icon name="rotate-ccw" size={16} />
			</button>
		</div>
	</div>
	{#each dimsList as row (row.d)}
		<div
			class="filter-dim-row flex items-center gap-1 py-0.5 text-sm{hideDimNames
				? ' no-dim-name'
				: ''}"
			data-dim={row.d}
		>
			<span class="dim-symbol w-7 shrink-0 text-center text-md font-semibold">
				<Katex tex={row.sym} />
			</span>
			{#if row.name}
				<span class="dim-name min-w-0 flex-auto overflow-hidden text-ellipsis whitespace-nowrap text-sm text-text">
					{row.name}
				</span>
			{/if}
			<CSelect
				compact
				ariaLabel={row.name || row.d}
				value={row.entry.op}
				options={OPS.map((op) => ({ value: op, label: opSymbol(op) }))}
				onchange={(op) => filterState.setDimOp(row.d, op)}
			/>
			<input
				type="text"
				class={DIM_VAL}
				value={row.entry.val}
				inputmode="text"
				autocomplete="off"
				spellcheck="false"
				placeholder="0"
				aria-label="{row.name || row.d} value"
				oninput={(e) => dimInput(e, row.d)}
				onchange={(e) => dimChange(e, row.d)}
			/>
		</div>
	{/each}
</div>

<div>
	<div class="section-label-row my-3 mb-1.5 flex flex-wrap items-center justify-between gap-1">
		<div class="section-label m-0 text-xs tracking-[0.05em] text-text-secondary">
			{ui('detail.quantity', 'Quantity')}
		</div>
		<div class="filter-buttons flex flex-wrap justify-end">
			{#if isFormulas && filterState.qty.length >= 2}
				<button
					class="{FILTER_BTN}{modeOr.qty ? ' active text-accent' : ''}"
					id="qty-mode-toggle"
					type="button"
					title={ui(
						modeOr.qty ? 'filter.qty_mode_or' : 'filter.qty_mode_and',
						'Quantity AND/OR'
					)}
					onclick={() => toggleMode('qty_mode')}
				>
					<Icon name={modeOr.qty ? 'squares-unite' : 'squares-intersect'} size={16} />
				</button>
			{/if}
			<button
				class="{FILTER_BTN}{filterState.qty.length === 0
					? ' pointer-events-none opacity-35'
					: ''}"
				id="qty-reset"
				type="button"
				title={ui('filter.clear_qty', 'Clear quantities')}
				onclick={() => {
					filterState.resetQty();
					qtyQuery = '';
					qtyResultsOpen = false;
				}}
				onpointerdown={(e) => replayClass(e.currentTarget, 'icon-play')}
			>
				<Icon name="rotate-ccw" size={16} />
			</button>
		</div>
	</div>
	<div class="filter-qty-search-wrap relative mb-2">
		<label for="qty-search" class="sr-only">
			{ui('filter.search_quantity', 'Search quantity')}
		</label>
		<input
			type="text"
			class="text-field w-full rounded-sm border border-border bg-bg px-2 py-1 text-sm text-text"
			id="qty-search"
			placeholder={ui('filter.search_quantity', 'Search quantity')}
			autocomplete="off"
			bind:value={qtyQuery}
			oninput={onQtyInput}
			onfocus={onQtyFocus}
			onclick={() => renderQtyResults(qtyQuery)}
			onblur={onQtyBlur}
		/>
		<div
			class={QTY_RESULTS}
			id="qty-results"
			role="listbox"
			tabindex="-1"
			class:open={qtyResultsOpen}
		>
			{#each qtyResults as item (item.id)}
				{@const selected = filterState.qty.indexOf(item.id) !== -1}
				<div
					class="qty-result flex cursor-pointer gap-1.5 rounded-sm px-2 py-1 text-sm text-text hover:bg-bg-secondary{selected
						? ' selected pointer-events-none opacity-50'
						: ''}"
					role="option"
					aria-selected={selected}
					data-kind="qty"
					data-insert={item.id}
					data-search="{item.id} {item.symbol || ''} {item.name || ''}"
					tabindex="0"
					onclick={() => addQty(item.id)}
					onkeydown={(e) => {
						if (e.key === 'Enter' || e.key === ' ') {
							e.preventDefault();
							addQty(item.id);
						}
					}}
				>
					{#if item.symbol}
						<span class="qty-sym shrink-0 font-semibold"><Katex tex={item.symbol} /></span>
					{/if}<span class="qty-result-name">{item.name || item.id}</span>
				</div>
			{/each}
		</div>
		<div class="qty-chips my-1.5 flex flex-wrap gap-1 empty:hidden" id="qty-chips">
			{#each filterState.qty as qid (qid)}
				{@const q = allQuantities.find((x) => x.id === qid)}
				<span
					class={QTY_CHIP}
					data-qty={qid}
				>
					{#if q && q.symbol}
						<Katex tex={q.symbol} />
					{:else if q && q.name}
						{q.name}
					{:else}
						{qid}
					{/if}<span
						class={QTY_CHIP_X}
						role="button"
						tabindex="-1"
						data-qty={qid}
						onclick={() => removeQty(qid)}
						onkeydown={(e) => {
							if (e.key === 'Enter' || e.key === ' ') {
								e.preventDefault();
								removeQty(qid);
							}
						}}
					>
						<Icon name="x" size={12} />
					</span>
				</span>
			{/each}
		</div>
	</div>

	<div class="sort-wrap mt-3" id="sort-wrap">
		<div class="section-label mx-0 mt-3 mb-1.5 text-xs tracking-[0.05em] text-text-secondary">
			{ui('sort.section', 'Sort')}
		</div>
		<div class="sort-control relative">
			<CSelect
				id="sort-trigger"
				fullWidth
				ariaLabel={ui('sort.section', 'Sort')}
				value={sortValue}
				options={sortOptions}
				onchange={(v) => filterState.setSort(v)}
			/>
		</div>
	</div>

	<div class="diff-wrap mt-auto pt-3">
		<div class="section-label-row my-3 mb-1.5 flex flex-wrap items-center justify-between gap-1">
			<div class="section-label m-0 text-xs tracking-[0.05em] text-text-secondary">
				{ui('detail.difficulty', 'Difficulty')}
			</div>
			<div class="filter-buttons flex flex-wrap justify-end">
				<button
					class="{FILTER_BTN}{diffMin === 1 && diffMax === 10
						? ' pointer-events-none opacity-35'
						: ''}"
					id="diff-reset"
					type="button"
					title={ui('filter.reset_diff', 'Reset difficulty')}
					onclick={() => {
						diffMin = 1;
						diffMax = 10;
						filterState.resetDiff();
					}}
					onpointerdown={(e) => replayClass(e.currentTarget, 'icon-play')}
				>
					<Icon name="rotate-ccw" size={16} />
				</button>
			</div>
		</div>
		<div class="diff-sliders" role="button" tabindex="-1" onpointerdown={bindDiffPointer}>
			<div class="diff-track"></div>
			<div class="diff-fill" id="diff-fill" style={diffFillStyle}></div>
			<input
				type="range"
				id="diff-min"
				min="1"
				max="10"
				step="any"
				value={diffMin}
				aria-label={ui('detail.difficulty_min', 'Minimum difficulty')}
				oninput={onDiffInput}
				onchange={onDiffChange}
			/>
			<input
				type="range"
				id="diff-max"
				min="1"
				max="10"
				step="any"
				value={diffMax}
				aria-label={ui('detail.difficulty_max', 'Maximum difficulty')}
				oninput={onDiffInput}
				onchange={onDiffChange}
			/>
		</div>
		<div class="diff-vals flex justify-between text-xs text-text-secondary">
			<span id="diff-min-val">{Math.round(diffMin)}</span>
			<span id="diff-max-val">{Math.round(diffMax)}</span>
		</div>
	</div>
</div>
