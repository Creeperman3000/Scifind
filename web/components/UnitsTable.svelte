<script>
	import { getJSON, ui } from '$lib/core.svelte.js';
	import { withSel } from '$lib/selection.svelte.js';
	import Katex from './Katex.svelte';
	import Icon from './Icon.svelte';

	let {
		units = null,
		tableData = null,
		siSections = [],
		fixedRef = false,
		quantityId = ''
	} = $props();

	const TH = 'relative border border-border bg-bg-secondary px-2.5 py-1.5 pr-7 text-left font-semibold';
	const TD = 'border border-border px-2.5 py-1.5 pr-7 text-left';
	const SORT_BTN = [
		'units-sort-btn absolute top-1/2 right-2.5 inline-flex cursor-pointer items-center',
		'justify-center rounded-sm border-0 bg-transparent p-0 text-text-secondary',
		'hover:bg-bg-secondary hover:text-text'
	].join(' ');
	const REF_BTN = 'units-ref-btn filter-btn';
	const CARET_BTN = [
		'si-caret-btn mx-auto my-0 flex w-fit cursor-pointer items-center justify-center',
		'rounded-sm border-0 bg-transparent px-2.5 py-0.5 text-text-secondary',
		'transition-transform duration-200 hover:bg-bg-secondary hover:text-text'
	].join(' ');
	const SI_ROW = [
		'si-toggle-row cursor-pointer',
		'[&>td]:border [&>td]:border-border [&>td]:px-2.5 [&>td]:py-1.5 [&>td]:pr-7',
		'hover:[&>td]:bg-bg-secondary'
	].join(' ');

	let refId = $state(null);
	let loading = $state(false);
	let latexByRef = $state({});
	let cols = $state({});
	let refLabels = $state({});
	let sortOrder = $state(['system', 'offset', 'value', 'name']);
	let sortDirs = $state({ system: 1, offset: 1, value: 1, name: 1 });
	let sortActive = $state(null);
	let siOpen = $state({});
	const SORT_COLS = { unit: ['name'], system: ['system'], conversion: ['offset', 'value'] };
	const stripHtml = (raw) => {
		const tmp = document.createElement('div');
		tmp.innerHTML = raw || '';
		return (tmp.textContent || tmp.innerText || '').trim();
	};

	$effect(() => {
		const td = tableData;
		if (!td) return;
		const byRef = {};
		const labels = {};
		(td.entries || []).concat(td.si_entries || []).forEach((entry) => {
			const col = byRef[entry.id] || (byRef[entry.id] = {});
			col[td.ref] = entry.latex;
			labels[entry.id] = stripHtml(entry.label || entry.name || entry.id);
		});
		latexByRef = byRef;
		refLabels = labels;
		cols = { [td.ref]: true };
		refId = td.ref;
		loading = false;
	});

	async function pickRef(unitId) {
		const td = tableData;
		if (!td || loading || unitId == null || unitId === refId || !latexByRef[unitId]) return;
		if (cols[unitId]) {
			refId = unitId;
			return;
		}
		const prev = refId;
		refId = unitId;
		loading = true;
		try {
			const params = new URLSearchParams();
			params.set('quantity', quantityId || td.quantity);
			params.set('ref', unitId);
			Object.keys(latexByRef).forEach((id) => params.append('id', id));
			const data = await getJSON('/api/units-column?' + params.toString());
			if (td !== tableData || !data || data.ref !== unitId || !data.column) {
				throw new Error('bad column');
			}
			Object.keys(data.column).forEach((id) => {
				if (latexByRef[id]) latexByRef[id][unitId] = data.column[id];
			});
			cols = { ...cols, [unitId]: true };
		} catch {
			refId = prev;
		} finally {
			loading = false;
		}
	}
	const convLatex = (row) => {
		if (row.id === refId) return null;
		if (loading) return '…';
		const col = latexByRef[row.id];
		const latex = col ? col[refId] : null;
		return latex == null ? null : latex;
	};
	const sortVal = (row, key) => {
		if (key === 'system') {
			const sys = parseInt(row.s_sys, 10);
			return [Number.isFinite(sys) ? sys : 2, row.s_sysname || ''];
		}
		if (key === 'offset' || key === 'value') {
			const v = parseFloat(key === 'offset' ? row.s_aff : row.s_val);
			return isNaN(v) ? Infinity : v;
		}
		return row.s_name || '';
	};
	function cmpRows(a, b) {
		for (let i = 0; i < sortOrder.length; i++) {
			const k = sortOrder[i];
			const dir = sortDirs[k] || 1;
			let cmp = 0;
			if (k === 'system') {
				const av = sortVal(a, 'system');
				const bv = sortVal(b, 'system');
				cmp = av[0] - bv[0] || (av[1] < bv[1] ? -1 : av[1] > bv[1] ? 1 : 0);
			} else if (k === 'offset' || k === 'value') {
				cmp = sortVal(a, k) - sortVal(b, k);
			} else {
				const an = a.s_name || '';
				const bn = b.s_name || '';
				cmp = an < bn ? -1 : an > bn ? 1 : 0;
			}
			if (cmp) return dir * cmp;
		}
		return 0;
	}
	const sorted = (rows) => (rows ? [...rows].sort(cmpRows) : []);
	function sortIcon(col) {
		const keys = SORT_COLS[col] || [];
		if (col === sortActive && keys.length) {
			return (sortDirs[keys[0]] || 1) === 1 ? 'chevron-up' : 'chevron-down';
		}
		return 'chevrons-up-down';
	}
	function sortUnits(col) {
		const keys = SORT_COLS[col];
		if (!keys) return;
		if (sortActive === col) {
			const dirs = { ...sortDirs };
			keys.forEach((k) => (dirs[k] = -(dirs[k] || 1)));
			sortDirs = dirs;
		} else {
			sortOrder = keys.concat(sortOrder.filter((k) => keys.indexOf(k) < 0));
			sortDirs = { ...sortDirs };
			keys.forEach((k) => (sortDirs[k] = 1));
			sortActive = col;
		}
	}
	const toggleSi = (i) => {
		siOpen = { ...siOpen, [i]: !siOpen[i] };
	};
</script>

{#snippet sortBtn(col, label)}
	<button
		type="button"
		class={SORT_BTN}
		data-col={col}
		aria-label={ui('tooltip.sort_by', 'Sort by') + ' ' + label}
		onclick={() => sortUnits(col)}
	>
		<Icon name={sortIcon(col)} size={14} />
	</button>
{/snippet}

{#snippet unitsHead()}
	<thead>
		<tr>
			<th class={TH}>
				{ui('detail.unit', 'Unit')}{@render sortBtn('unit', 'unit')}
			</th>
			<th class={TH}>
				{ui('detail.system', 'System')}{@render sortBtn('system', 'system')}
			</th>
			<th class={TH}>
				{ui('detail.conversion_to', 'Conversion to')}
				<span class="units-ref-name">{refLabels[refId] || ''}</span>
				{@render sortBtn('conversion', 'conversion')}
			</th>
		</tr>
	</thead>
{/snippet}

{#snippet refButton(unitId)}
	{#if !fixedRef}
		<button
			type="button"
			class={REF_BTN}
			data-unit-id={unitId}
			title={ui('detail.reference_unit', 'Reference unit')}
			aria-label={ui('detail.reference_unit', 'Reference unit')}
			aria-pressed={unitId === refId}
			disabled={unitId === refId}
			onclick={() => pickRef(unitId)}
		>
			<span class="ref-ic ref-ic-offer"><Icon name="circle" size={14} /></span>
			<span class="ref-ic ref-ic-active"><Icon name="circle-dot" size={14} /></span>
		</button>
	{/if}
{/snippet}

{#if (units && units.length) || siSections.length}
	<div class="detail-section mb-5">
		<h3 class="mb-2 text-[1rem] tracking-[0.05em] text-text-secondary">{ui('detail.units', 'Units')}</h3>
		{#if units && units.length}
			<table class="units-table w-full border-collapse text-lg" data-units-dynamic>
				<colgroup><col class="units-c1" /><col class="units-c2" /><col class="units-c3" /></colgroup>
				{@render unitsHead()}
				<tbody>
					{#each sorted(units) as u (u.id)}
						<tr
							data-unit-id={u.id}
							data-s-sys={u.s_sys}
							data-s-sysname={u.s_sysname}
							data-s-aff={u.s_aff}
							data-s-val={u.s_val}
							data-s-name={u.s_name}
							class:is-ref={u.id === refId}
						>
							<td class="whitespace-nowrap border border-border px-2.5 py-1.5 pr-7 text-left">
								<Katex tex={u.symbol_latex} />{@html ' ' + (u.name_html || '')}{@render refButton(u.id)}
							</td>
							<td class={TD}>{u.system || ui('unit.system_any', 'any')}</td>
							<td class="uv-conv border border-border px-2.5 py-1.5 pr-7 text-left">
								{#if convLatex(u) == null}&ndash;{:else}<Katex tex={convLatex(u)} />{/if}
							</td>
						</tr>
					{/each}
				</tbody>
			</table>
		{/if}
		{#each siSections as section, i}
			<div class="si-prefix-section">
				<table
					class="units-table si-prefix-table mt-4 w-full border-collapse text-lg"
					data-units-dynamic
					class:si-expanded={!!siOpen[i]}
				>
					<colgroup><col class="units-c1" /><col class="units-c2" /><col class="units-c3" /></colgroup>
					{#if (!units || !units.length) && i === 0}
						{@render unitsHead()}
					{/if}
					<tbody>
						{#each sorted(section.payload) as p (p.id)}
							<tr
								data-unit-id={p.id}
								data-exp={p.exp ?? undefined}
								data-s-sys={p.s_sys}
								data-s-sysname={p.s_sysname}
								data-s-aff={p.s_aff}
								data-s-val={p.s_val}
								data-s-name={p.s_name}
								class:si-extra={!!p.collapsed}
								class:is-ref={p.id === refId}
							>
								<td class="whitespace-nowrap border border-border px-2.5 py-1.5 pr-7 text-left">
									<Katex tex={p.symbol_latex} />{#if p.link_unit_id}{' '}<a
											class="text-accent hover:underline"
											href={withSel('/unit/' + encodeURIComponent(p.link_unit_id))}
										>{@html p.name}</a>{:else}{@html ' ' + (p.name || '')}{/if}{@render refButton(p.id)}
								</td>
								<td class={TD}>{p.system_key ? ui(p.system_key, p.system_key) : ''}</td>
								<td class="uv-conv border border-border px-2.5 py-1.5 pr-7 text-left">
									{#if convLatex(p) == null}&ndash;{:else}<Katex tex={convLatex(p)} />{/if}
								</td>
							</tr>
						{/each}
						<tr
							class={SI_ROW}
							aria-expanded={!!siOpen[i]}
							title={siOpen[i]
								? ui('detail.si_show_less', 'Show fewer prefixes')
								: ui('detail.si_show_all', 'Show all prefixes')}
							onclick={(e) => {
								if (e.target instanceof Element && e.target.closest('a')) return;
								toggleSi(i);
							}}
						>
							<td colspan="3" class="text-center">
								<button
									type="button"
									class={CARET_BTN}
									aria-label={ui('detail.si_show_all', 'Show all prefixes')}
									tabindex="-1"
								>
									<Icon name="chevron-down" size={14} />
								</button>
							</td>
						</tr>
					</tbody>
				</table>
			</div>
		{/each}
	</div>
{/if}
