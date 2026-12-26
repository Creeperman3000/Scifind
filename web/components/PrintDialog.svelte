<script>
	import {
		print,
		printGeom,
		PAPER_NAMES,
		paperLabel,
		clamp,
		PVIEW_CSS,
		printNow
	} from '$lib/print.svelte.js';
	import { fitCards, resetCardSizes, fitZoomFor, applyPreviewZoom } from '$lib/preview-fit.js';
	import { selection, ID_RE } from '$lib/selection.svelte.js';
	import { ui, bootstrap } from '$lib/core.svelte.js';
	import Icon from './Icon.svelte';
	import Katex from './Katex.svelte';
	import CSelect from './CSelect.svelte';

	let fCollapsed = $state(true);
	let qCollapsed = $state(true);
	let rendering = $state(false);
	let previewZoom = $state(1);
	let previewFit = 1;
	let pvEl = $state(null);
	let zoomWrap = $state(null);
	let closeBtn = $state(null);

	const LAYOUT_TABS = [
		['l1', 'book-alert', 'print.layout_l1', 'Equations'],
		['l2', 'notebook-text', 'print.layout_l2', 'Both'],
		['l3', 'playing-cards-fan', 'print.layout_l3', 'Flash cards']
	];
	const PAPER_OPTIONS = PAPER_NAMES.map((p) => ({ value: p, label: paperLabel(p) }));
	const ICON_BTN = [
		'filter-btn inline-flex cursor-pointer items-center justify-center',
		'rounded-sm border-0 bg-transparent p-0.5 leading-none'
	].join(' ');
	const ICON_BTN_TEXT = ICON_BTN + ' text-text hover:bg-bg-secondary';
	const PRINT_ROW = [
		'opt-check print-row flex w-full cursor-pointer items-center gap-2 rounded-sm',
		'px-2 py-1.5 text-md text-text transition-colors duration-[120ms]',
		'hover:bg-bg-secondary'
	].join(' ');
	const PRINT_EDIT_BTN = [
		'filter-btn print-row-edit ml-auto inline-flex shrink-0 cursor-pointer',
		'items-center justify-center rounded-sm border-0 bg-transparent p-0.5',
		'leading-none hover:bg-bg-secondary'
	].join(' ');
	const LAYOUT_TAB = [
		'view-tab flex flex-1 cursor-pointer flex-col items-center justify-center',
		'gap-0.5 rounded-md border px-2 py-1.5 text-center text-sm'
	].join(' ');
	const g = $derived(printGeom(print.cols, print.rows, print.borders, print.paper || 'a4'));
	const gapMm = $derived(
		(
			Math.max(1.0, Math.min(4.0, 0.12 * (g.cellH || g.textH / g.rows))) * 0.35146
		).toFixed(2)
	);
	const backNameSize = (colW) => (colW >= 30 ? '14.4pt' : colW >= 20 ? '12pt' : '10pt');

	function sliderInput(e) {
		const inp = e.currentTarget;
		const out = document.getElementById(inp.id + '-val');
		if (out) out.textContent = inp.value;
		const fill = document.getElementById(inp.id + '-fill');
		if (fill) {
			const lo = parseFloat(inp.min);
			fill.style.width =
				((parseFloat(inp.value) - lo) / (parseFloat(inp.max) - lo)) * 100 + '%';
		}
	}

	function gridStyle() {
		const nogap = print.borders ? '' : 'gap:' + (2 * (g.tabsep || 2)).toFixed(2) + 'mm;';
		return (
			'left:' + g.left + 'mm;top:' + g.top + 'mm;width:' + g.textW +
			'mm;height:' + g.textH + 'mm;' + nogap +
			'grid-template-columns:repeat(' + g.cols + ',minmax(0,1fr));' +
			'grid-template-rows:repeat(' + g.rows + ',minmax(0,1fr))'
		);
	}

	const items = $derived(selection.hasSelection() ? print.printItems() : []);
	const pages = $derived(print.printPageList(g, items, print.layout));
	const nameOf = (cache, id) => cache[id] || { id, name: id };

	const fRows = $derived.by(() => {
		void print.dataVersion;
		const fD = (print.data && print.data.formulas) || [];
		const fsel = selection.getF();
		const off = selection.store.off;
		const seen = Object.create(null);
		const rows = [];
		for (const entry of fD) {
			if (fsel.indexOf(entry.id) !== -1 && !off[entry.id]) {
				seen[entry.id] = 1;
				rows.push({
					kind: 'f',
					id: entry.id,
					name: entry.name,
					symbol: '',
					checked: true
				});
			}
		}
		for (const id of fsel) {
			if (seen[id]) continue;
			seen[id] = 1;
			rows.push({
				kind: 'f',
				id,
				name: nameOf(print.knownF, id).name,
				symbol: '',
				checked: !off[id]
			});
		}
		Object.keys(print.knownF).forEach((k) => {
			if (!seen[k]) {
				rows.push({
					kind: 'f',
					id: k,
					name: print.knownF[k].name,
					symbol: '',
					checked: false
				});
			}
		});
		selection.store.cf.forEach((c) => {
			const id = c && c.i;
			if (!id || seen[id] || fsel.indexOf(id) !== -1) return;
			seen[id] = 1;
			rows.push({ kind: 'f', id, name: c.n || id, symbol: '', checked: !off[id] });
		});
		return rows;
	});

	const qRows = $derived.by(() => {
		void print.dataVersion;
		const qD = (print.data && print.data.quantities) || [];
		const cD = (print.data && print.data.custom_quantities) || [];
		const sD = (print.data && print.data.in_formula_new) || [];
		const qsel = selection.getQ();
		const off = selection.store.qoff;
		const seen = Object.create(null);
		const rows = [];
		const qAll = qD.concat(cD.filter((e) => qD.indexOf(e) === -1));
		for (const entry of qAll) {
			if (qsel.indexOf(entry.id) !== -1 && !off[entry.id]) {
				seen[entry.id] = 1;
				rows.push({
					kind: 'q',
					id: entry.id,
					name: entry.name,
					symbol: entry.symbol || '',
					checked: true
				});
			}
		}
		for (const id of qsel) {
			if (seen[id]) continue;
			seen[id] = 1;
			const kn = nameOf(print.knownQ, id);
			rows.push({
				kind: 'q',
				id,
				name: kn.name,
				symbol: kn.symbol || '',
				checked: !off[id]
			});
		}
		for (const entry of sD) {
			if (seen[entry.id]) continue;
			seen[entry.id] = 1;
			rows.push({
				kind: 'q',
				id: entry.id,
				name: entry.name,
				symbol: entry.symbol || '',
				checked: false
			});
		}
		Object.keys(print.knownQ).forEach((k) => {
			if (!seen[k]) {
				rows.push({
					kind: 'q',
					id: k,
					name: print.knownQ[k].name,
					symbol: print.knownQ[k].symbol || '',
					checked: false
				});
			}
		});
		selection.store.cq.forEach((c) => {
			const id = c && c.i;
			if (!id || seen[id] || qsel.indexOf(id) !== -1) return;
			seen[id] = 1;
			rows.push({
				kind: 'q',
				id,
				name: c.n || id,
				symbol: c.s || '',
				checked: !off[id]
			});
		});
		return rows;
	});

	$effect(() => {
		void JSON.stringify(selection.selectionPayload());
		if (!print.open) return;
		print.refreshLists();
	});
	$effect(() => {
		if (print.open) {
			fCollapsed = true;
			qCollapsed = true;
		}
	});

	const addAllActive = $derived.by(() => {
		const boxes = qRows;
		return boxes.length > 0 && boxes.filter((r) => !r.checked).length === 0;
	});
	const onCheck = (kind, pid, checked) => selection.setPrintChecked(kind, pid, checked);

	function onAddAll() {
		if (qRows.length && !qRows.filter((r) => !r.checked).length) {
			selection.updateSelection('selected_quantities', []);
			return;
		}
		const news = ((print.data && print.data.in_formula_new) || [])
			.map((x) => x.id)
			.filter((id) => ID_RE.test(id) && selection.getQ().indexOf(id) === -1);
		if (news.length) {
			selection.packSelectAll('selected_quantities', selection.getQ(), news);
		}
	}

	function applyZoom() {
		applyPreviewZoom(zoomWrap, previewFit, previewZoom);
	}

	function setPreviewZoom(nz, cx, cy) {
		const pv = pvEl;
		if (!pv) return;
		nz = Math.min(4, Math.max(0.4, nz));
		if (nz === previewZoom) return;
		const r = pv.getBoundingClientRect();
		const cs = getComputedStyle(pv);
		const ox =
			(parseFloat(cs.borderLeftWidth) || 0) + (parseFloat(cs.paddingLeft) || 0);
		const oy =
			(parseFloat(cs.borderTopWidth) || 0) + (parseFloat(cs.paddingTop) || 0);
		const oz = previewFit * previewZoom;
		const sx =
			(pv.scrollLeft + (cx === undefined ? r.width / 2 : cx - r.left) - ox) /
			(oz || 1);
		const sy =
			(pv.scrollTop + (cy === undefined ? r.height / 2 : cy - r.top) - oy) /
			(oz || 1);
		previewZoom = nz;
		applyZoom();
		const z = previewFit * previewZoom;
		pv.scrollLeft = sx * z + ox - (cx === undefined ? r.width / 2 : cx - r.left);
		pv.scrollTop = sy * z + oy - (cy === undefined ? r.height / 2 : cy - r.top);
	}

	function onWheel(e) {
		if (!e.ctrlKey) return;
		e.preventDefault();
		setPreviewZoom(
			previewZoom * Math.exp(-e.deltaY * 0.002),
			e.clientX,
			e.clientY
		);
	}

	let pinchD0 = 0;
	let pinchZ0 = 1;
	const touchDist = (t) =>
		Math.sqrt(
			(t[0].clientX - t[1].clientX) ** 2 +
				(t[0].clientY - t[1].clientY) ** 2
		);

	function onTouchStart(e) {
		if (e.touches.length === 2) {
			pinchD0 = touchDist(e.touches);
			pinchZ0 = previewZoom;
		}
	}

	function onTouchMove(e) {
		if (e.touches.length !== 2 || !pinchD0) return;
		e.preventDefault();
		const d = touchDist(e.touches);
		if (d > 0) {
			setPreviewZoom(
				(pinchZ0 * d) / pinchD0,
				(e.touches[0].clientX + e.touches[1].clientX) / 2,
				(e.touches[0].clientY + e.touches[1].clientY) / 2
			);
		}
	}

	const onTouchEnd = (e) => {
		if (e.touches.length < 2) pinchD0 = 0;
	};

	$effect(() => {
		const style = document.createElement('style');
		style.textContent = PVIEW_CSS;
		document.head.appendChild(style);
		return () => style.remove();
	});

	$effect(() => {
		const pv = pvEl;
		const zw = zoomWrap;
		const count = pages.length;
		const open = print.open;
		void print.showPreview;
		if (!pv || !open || !count) {
			rendering = false;
			print.ready = false;
			return;
		}
		let cancelled = false;
		let raf = 0;
		let fontTimer = null;
		let fallbackTimer = null;
		let resizeTimer = null;
		rendering = true;
		print.ready = false;
		const render = () => {
			if (cancelled || !pv.isConnected) return;
			if (zw) zw.style.zoom = '';
			resetCardSizes(pv);
			fitCards(pv);
			fitCards(pv);
			previewFit = fitZoomFor(pv);
			applyPreviewZoom(zw, previewFit, previewZoom);
			rendering = false;
			print.ready = true;
		};
		raf = requestAnimationFrame(() => {
			raf = 0;
			if (cancelled) return;
			if (document.fonts && document.fonts.ready) {
				Promise.race([
					document.fonts.ready,
					new Promise((resolve) => {
						fontTimer = setTimeout(resolve, 3000);
					})
				]).then(() => {
					if (!cancelled) render();
				});
			} else {
				render();
			}
		});
		const onResize = () => {
			clearTimeout(resizeTimer);
			resizeTimer = setTimeout(() => {
				resizeTimer = null;
				if (!cancelled && print.open) render();
			}, 300);
		};
		fallbackTimer = setTimeout(() => {
			if (!cancelled && !print.ready) {
				rendering = false;
				print.ready = true;
			}
		}, 10000);
		window.addEventListener('resize', onResize);
		return () => {
			cancelled = true;
			if (raf) cancelAnimationFrame(raf);
			clearTimeout(fontTimer);
			clearTimeout(fallbackTimer);
			clearTimeout(resizeTimer);
			window.removeEventListener('resize', onResize);
		};
	});

	$effect(() => {
		const pv = pvEl;
		if (!pv || !print.open) return;
		pv.addEventListener('wheel', onWheel, { passive: false });
		pv.addEventListener('touchstart', onTouchStart, { passive: true });
		pv.addEventListener('touchmove', onTouchMove, { passive: false });
		pv.addEventListener('touchend', onTouchEnd, { passive: true });
		pv.addEventListener('dblclick', onDblClick);
		return () => {
			pv.removeEventListener('wheel', onWheel);
			pv.removeEventListener('touchstart', onTouchStart);
			pv.removeEventListener('touchmove', onTouchMove);
			pv.removeEventListener('touchend', onTouchEnd);
			pv.removeEventListener('dblclick', onDblClick);
		};
	});
	const onDblClick = () => setPreviewZoom(1);
	$effect(() => {
		if (print.open && closeBtn) closeBtn.focus();
	});
</script>

{#snippet printRow(kind, row)}
	{@const edited =
		kind === 'f'
			? selection.isEditedF(row.id) || selection.isCustomF(row.id)
			: selection.isEditedQ(row.id) || selection.isCustomQ(row.id)}
	<li>
		<label
			class="{PRINT_ROW}{row.checked ? '' : ' is-off'}"
		>
			<input
				type="checkbox"
				data-print-check="{kind}:{row.id}"
				checked={row.checked}
				onchange={(e) => onCheck(kind, row.id, e.target.checked)}
			/>
			<span class="box" aria-hidden="true"></span>
			{#if row.symbol}
				<span class="print-row-sym shrink-0 font-semibold">
					<Katex tex={row.symbol} />
				</span>
			{/if}
			<span class="print-row-name min-w-0 flex-1 [overflow-wrap:anywhere]">{row.name}</span>
			<button
				{...{ [kind === 'f' ? 'data-edit-formula' : 'data-edit-quantity']: row.id }}
				type="button"
				class="{PRINT_EDIT_BTN}{edited ? ' is-edited' : ''}"
				title={ui(kind === 'f' ? 'print.edit_formula' : 'print.edit_quantity', 'Edit')}
				aria-label="{ui(
					kind === 'f' ? 'print.edit_formula' : 'print.edit_quantity',
					'Edit'
				)}: {row.name}"
				onclick={(e) => {
					e.preventDefault();
					e.stopPropagation();
					if (kind === 'f') print.openFormulaEditor(row.id);
					else print.openQuantityEditor(row.id);
				}}
			>
				<Icon name="pencil" size={14} />
			</button>
		</label>
	</li>
{/snippet}

{#snippet slider(id, key, fallback, value, defaultValue, onChange)}
	<div class="opt-group">
		<div class="section-label-row flex flex-wrap items-center justify-between gap-1">
			<div class="section-label">{ui(key, fallback)}</div>
			<output id="{id}-val">{value}</output>
		</div>
		<div class="opt-slider">
			<div class="opt-track"></div>
			<div
				class="opt-fill"
				id="{id}-fill"
				style="width:{((value - 1) / 31) * 100}%"
			></div>
			<input
				type="range"
				id={id}
				min="1"
				max="32"
				step="1"
				value={value}
				aria-label={ui(key, fallback)}
				oninput={sliderInput}
				onchange={(e) => {
					const v = clamp(e.target.value, defaultValue, 1, 32);
					onChange(v);
					e.target.value = v;
				}}
			/>
		</div>
	</div>
{/snippet}

{#snippet addFormula()}
	<button
		class="{ICON_BTN_TEXT}"
		id="print-add-formula"
		type="button"
		title={ui('print.custom_add', 'Add custom')}
		aria-label={ui('print.custom_add', 'Add custom')}
		onclick={() => print.openFormulaEditor(null)}
	>
		<Icon name="plus" size={16} />
	</button>
{/snippet}

{#snippet addQuantity()}
	<button
		class="{ICON_BTN_TEXT}{addAllActive ? ' active text-accent' : ''}"
		id="print-add-all"
		type="button"
		title={ui('print.add_all', 'Add all')}
		aria-pressed={addAllActive}
		onclick={onAddAll}
	>
		<Icon name="check-check" size={16} />
	</button>
	<button
		class="{ICON_BTN_TEXT}"
		id="print-add-quantity"
		type="button"
		title={ui('print.custom_add', 'Add custom')}
		aria-label={ui('print.custom_add', 'Add custom')}
		onclick={() => print.openQuantityEditor(null)}
	>
		<Icon name="plus" size={16} />
	</button>
{/snippet}

{#snippet listSection(wrapId, listId, key, fallback, collapsed, toggle, rows, extra)}
	<div class="opt-group" id={wrapId}>
		<div class="section-label-row flex flex-wrap items-center justify-between gap-1">
			<div class="section-label">{ui(key, fallback)}</div>
			<div class="filter-buttons flex flex-wrap justify-end">
				{@render extra()}
				<button
					class="{ICON_BTN_TEXT}"
					type="button"
					aria-expanded={!collapsed}
					aria-controls={listId}
					onclick={toggle}
				>
					<span class="token-section-icon inline-flex">
						<Icon name={collapsed ? 'chevron-down' : 'chevron-up'} size={16} />
					</span>
				</button>
			</div>
		</div>
		<ul
			class="print-list flex list-none flex-col gap-0.5"
			id={listId}
			data-collapsed={collapsed ? '1' : undefined}
		>
			{#each rows as row (row.kind + ':' + row.id)}
				{@render printRow(row.kind, row)}
			{/each}
		</ul>
	</div>
{/snippet}

<div
	class="modal-overlay"
	id="print-dialog"
	class:open={print.open}
	role="dialog"
	aria-modal="true"
	aria-label={ui('print.title', 'Print')}
>
	{#if print.open}
		<div class="modal-content print-content relative">
			<div class="dlg-head-row">
				<button
					bind:this={closeBtn}
					class="modal-close formula-copy-btn dlg-x"
					type="button"
					aria-label={ui('tooltip.close', 'Close')}
					onclick={() => print.closeDialog()}
				>
					<Icon name="x" size={16} />
				</button>
			</div>
			<div class="dlg-layout" id="print-layout" class:show-preview={print.showPreview}>
				<div class="dlg-preview-wrap">
					<div class="dlg-preview" id="print-preview" bind:this={pvEl}>
						{#if !items.length}
							<p class="print-hint">{ui('print.empty', 'Nothing selected')}</p>
						{:else}
							<div class="pview-zoom" bind:this={zoomWrap}>
								{#each pages as page, pi (pi)}
									<div class="pview-page" style="width:{g.pw}mm;height:{g.ph}mm">
										<div
											class="pview-grid{print.borders ? ' bordered' : ''}"
											style={gridStyle()}
										>
											{#each page.cells as cell, ci (ci)}
												{#if !cell}
													<div class="pcard pcard-empty" aria-hidden="true"></div>
												{:else if page.kind !== 'eq' && cell.name && !cell.eq}
													<div class="pcard">
														<div
															class="pcard-name pcard-name-back"
															style="--pcard-name-size:{backNameSize(g.colW)}"
														>
															{cell.name}
														</div>
													</div>
												{:else}
													<div class="pcard">
														{#if cell.eq}
															<div class="pcard-eq">
																<Katex tex={cell.eq} display={print.layout !== 'l1'} />
															</div>
														{/if}
														{#if page.kind !== 'eq' && cell.name}
															<div
																class="pcard-name"
																style={cell.eq ? 'margin-top:' + gapMm + 'mm' : ''}
															>
																{cell.name}
															</div>
														{/if}
													</div>
												{/if}
											{/each}
										</div>
									</div>
								{/each}
							</div>
						{/if}
					</div>
					<div class="print-loading" id="print-loading" hidden={!rendering}>
						{ui('print.preparing', 'Preparing…')}
					</div>
				</div>
				<div
					class="dlg-options"
					id="print-options"
					data-unit-system={bootstrap()?.unit_system || 'SI'}
				>
					<div class="dlg-side-scroll">
						<div class="opt-group">
							<div class="section-label">{ui('print.layout', 'Layout')}</div>
							<div class="view-tabs" id="print-layout-seg">
								{#each LAYOUT_TABS as [value, icon, key, label] (value)}
									<button
										type="button"
										class="{LAYOUT_TAB}{print.layout === value
											? ' active border-accent bg-accent text-on-accent'
											: ' border-border bg-bg text-text'}"
										onclick={() => (print.layout = value)}
									>
										<Icon name={icon} size={14} />
										{ui(key, label)}
									</button>
								{/each}
							</div>
						</div>
						{@render slider('print-cols', 'print.columns', 'Columns', print.cols, 4, (v) => (print.cols = v))}
						{@render slider('print-rows', 'print.rows', 'Rows', print.rows, 16, (v) => (print.rows = v))}
						<div class="opt-group">
							<label class="opt-check">
								<input
									type="checkbox"
									id="print-borders"
									checked={print.borders}
									onchange={(e) => (print.borders = !!e.target.checked)}
								/>
								<span class="box" aria-hidden="true"></span>
								<span>{ui('print.borders', 'Borders')}</span>
							</label>
						</div>
						<div class="opt-group">
							<div class="opt-select-row settings-item">
								<label class="section-label" for="print-paper">
									{ui('print.paper', 'Paper')}
								</label>
								<CSelect
									id="print-paper"
									options={PAPER_OPTIONS}
									value={print.paper || 'a4'}
									onchange={(v) => (print.paper = v)}
									ariaLabel={ui('print.paper', 'Paper')}
								/>
							</div>
						</div>
						{@render listSection(
							'print-fwrap',
							'print-flist',
							'print.formulas',
							'Formulas',
							fCollapsed,
							() => (fCollapsed = !fCollapsed),
							fRows,
							addFormula
						)}
						{@render listSection(
							'print-qwrap',
							'print-qlist',
							'print.quantities',
							'Quantities',
							qCollapsed,
							() => (qCollapsed = !qCollapsed),
							qRows,
							addQuantity
						)}
					</div>
					<div class="dlg-side-fixed">
						<button
							type="button"
							class="btn-ghost btn-block dlg-preview-toggle{print.showPreview ? ' active' : ''}"
							aria-pressed={print.showPreview}
							onclick={() => (print.showPreview = !print.showPreview)}
						>
							<Icon name={print.showPreview ? 'arrow-left' : 'eye'} size={14} />
							{print.showPreview ? ui('create.back', 'Back') : ui('print.preview', 'Preview')}
						</button>
						<button
							type="button"
							class="btn-primary btn-block disabled:opacity-35"
							disabled={!print.ready}
							onclick={printNow}
						>
							<Icon name="printer" size={14} />
							{ui('print.print_now', 'Print now')}
						</button>
					</div>
				</div>
			</div>
		</div>
	{/if}
</div>
