<script>
	import { ui } from '$lib/core.svelte.js';
	import Katex from './Katex.svelte';

	// Inputs stay uncontrolled; owners track values via oninput.
	let {
		vars = [],
		seeds = {},
		getVal = () => '',
		oninput = () => {},
		minRows = 3,
		showOccurrences = true
	} = $props();

	const TH = 'border border-border bg-bg-secondary px-2.5 py-1.5 pr-7 text-left font-semibold';
	const TD = 'border border-border px-2.5 py-1.5 pr-7 text-left';
	const INPUT = [
		'text-field w-full rounded-sm border border-border bg-bg',
		'px-2 py-1 text-sm text-text'
	].join(' ');
	const INPUT_DISABLED = [
		'text-field w-full cursor-default rounded-sm border border-border',
		'bg-transparent px-2 py-1 text-sm'
	].join(' ');
	const OCC = 'qty-occ ml-1 font-mono text-[0.85em] text-text-secondary';
	const occOf = (v) => showOccurrences && occ[v.key];

	/** #2/#3 suffixes for repeated id+alias occurrences. */
	const occ = $derived.by(() => {
		const counts = {};
		const seen = {};
		const idx = {};
		for (const v of vars) {
			const k = v.id + '|' + (v.alias || '');
			counts[k] = (counts[k] || 0) + 1;
			if (counts[k] > 1) {
				seen[k] = (seen[k] || 0) + 1;
				idx[v.key] = seen[k];
			}
		}
		return idx;
	});

	const placeholders = $derived.by(() => {
		const out = [];
		for (let i = 0; i < Math.max(minRows, vars.length); i++) out.push(vars[i] || null);
		return out;
	});

	function seedFor(key, field) {
		const s = seeds[key] && seeds[key][field];
		return s || {};
	}
</script>

{#if vars.length || minRows > 0}
<table class="var-table var-overrides-table w-full border-collapse text-lg">
	<colgroup><col class="var-c1 w-px" /><col class="var-c2" /><col class="var-c3" /></colgroup>
	<thead>
		<tr>
			<th class={TH}>{ui('detail.quantity', 'Quantity')}</th>
			<th class={TH}>{ui('create.column_symbol_override', 'Symbol Override')}</th>
			<th class={TH}>{ui('create.column_name_override', 'Name Override')}</th>
		</tr>
	</thead>
	<tbody>
		{#each placeholders as v, i (v ? v.key : 'ph' + i)}
			{#if v}
				<tr data-symbol={v.symbol || ''}>
					<td class="qty-sym-cell whitespace-nowrap border border-border px-2.5 py-1.5 pr-7 text-left">
						{#if v.symbol}<span class="qty-symbol inline-block min-w-[1.5em]"><Katex tex={v.symbol} /></span>{/if}
						{v.name || v.id}{#if v.alias}[{v.alias}]{/if}{#if occOf(v)} <span class={OCC}>#{occ[v.key]}</span>{/if}
					</td>
					<td class={TD}>
						<input
							data-key={v.key}
							data-field="symbol"
							class={INPUT}
							placeholder={seedFor(v.key, 'symbol').placeholder || ''}
							value={getVal(v.key, 'symbol') || ''}
							oninput={(e) => oninput(v.key, 'symbol', e.target.value)}
						/>
					</td>
					<td class={TD}>
						<input
							data-key={v.key}
							data-field="name"
							class={INPUT}
							placeholder={seedFor(v.key, 'name').placeholder || ''}
							value={getVal(v.key, 'name') || ''}
							oninput={(e) => oninput(v.key, 'name', e.target.value)}
						/>
					</td>
				</tr>
			{:else}
				<tr class="qty-row-placeholder opacity-40">
					<td class="qty-sym-cell whitespace-nowrap border border-border px-2.5 py-1.5 pr-7 text-left">&nbsp;</td>
					<td class={TD}>
						<input disabled class={INPUT_DISABLED} placeholder="" />
					</td>
					<td class={TD}>
						<input disabled class={INPUT_DISABLED} placeholder="" />
					</td>
				</tr>
			{/if}
		{/each}
	</tbody>
</table>
{/if}
