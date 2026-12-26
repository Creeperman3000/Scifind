<script>
	import { ui } from '$lib/core.svelte.js';
	import { withSel } from '$lib/selection.svelte.js';
	import { wrapSymbolInLatex } from '$lib/ui.js';
	import DetailHeader from '$components/DetailHeader.svelte';
	import UnitsTable from '$components/UnitsTable.svelte';
	import FormulaCard from '$components/FormulaCard.svelte';
	import Katex from '$components/Katex.svelte';
	import DescriptionParas from '$components/DescriptionParas.svelte';

	let { data } = $props();
	const q = $derived(data.quantity);
	const TH = 'border border-border bg-bg-secondary px-2.5 py-1.5 pr-7 text-left font-semibold';
	const TD = 'border border-border px-2.5 py-1.5 pr-7 text-left';
	const TD_NOWRAP = 'whitespace-nowrap border border-border px-2.5 py-1.5 pr-7 text-left';
	const GRID = [
		'formula-grid grid grid-cols-[repeat(auto-fill,minmax(280px,1fr))] gap-4',
		'[&>*]:[content-visibility:auto] [&>*]:[contain-intrinsic-size:auto_160px]'
	].join(' ');
	const relationLabel = (f) =>
		f.relation_type ? ui('relation.' + f.relation_type, f.relation_type) : '';
</script>

<svelte:head><title>{q.name}</title></svelte:head>

{#snippet formulaSection(titleKey, titleFallback, rows)}
	{#if rows && rows.length}
		<div class="detail-section mb-5">
			<h3 class="mb-2 text-[1rem] tracking-[0.05em] text-text-secondary">
				{ui(titleKey, titleFallback)}
			</h3>
			<div class={GRID}>
				{#each rows as f (f.id)}
					<FormulaCard
						kind="formula"
						id={f.id}
						latex={f.latex}
						name={f.name}
						relation={relationLabel(f)}
					/>
				{/each}
			</div>
		</div>
	{/if}
{/snippet}

<DetailHeader
	symbolLatex={wrapSymbolInLatex(q.symbol)}
	name={q.name}
	kindLabel={ui('detail.quantity', 'Quantity')}
	crumbs={q.breadcrumbs || []}
	dimLatex={data.dim_latex}
	difficulty={q.difficulty}
/>

<DescriptionParas text={q.description} />

<UnitsTable
	units={data.units}
	tableData={data.table_data}
	siSections={data.si_prefix_sections || []}
	fixedRef={false}
	quantityId={q.id}
/>

{#if data.constants && data.constants.length}
	<div class="detail-section mb-5">
		<h3 class="mb-2 text-[1rem] tracking-[0.05em] text-text-secondary">
			{ui('detail.constants', 'Constants')}
		</h3>
		<table class="units-table constants-table w-full border-collapse text-lg">
			<colgroup><col class="constants-c1 w-[35%]" /><col class="constants-c2" /></colgroup>
			<thead>
				<tr>
					<th class={TH}>{ui('detail.constant', 'Constant')}</th>
					<th class={TH}>{ui('detail.value', 'Value')}</th>
				</tr>
			</thead>
			<tbody>
				{#each data.constants as c (c.id)}
					<tr>
						<td class={TD_NOWRAP}>
							{#if c.symbol}<Katex tex={c.symbol} />{/if}
							<a
								class="text-accent hover:underline"
								href={withSel('/constant/' + encodeURIComponent(c.id))}
							>{c.name}</a>
						</td>
						<td class={TD}>
							{#if c.value_latex}
								<Katex
									tex={c.unit_symbol_latex
										? c.value_latex + ' \\; ' + c.unit_symbol_latex
										: c.value_latex}
								/>
							{:else}
								&ndash;
							{/if}
						</td>
					</tr>
				{/each}
			</tbody>
		</table>
	</div>
{/if}

{@render formulaSection('detail.primary_formulas', 'Primary formulas', data.primary_formulas)}
{@render formulaSection('detail.also_appears_in', 'Also appears in', data.nonprimary_formulas)}
{@render formulaSection('detail.related_formulas', 'Related formulas', data.related_formulas)}
