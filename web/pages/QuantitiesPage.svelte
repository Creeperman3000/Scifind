<script>
	import { ui } from '$lib/core.svelte.js';
	import { filterState } from '$lib/filters.svelte.js';
	import { createListState } from '$lib/list.svelte.js';
	import { selection, withSel } from '$lib/selection.svelte.js';
	import Katex from '$components/Katex.svelte';
	import LoadMoreBar from '$components/LoadMoreBar.svelte';
	import { htmlTexParts } from '$lib/ui.js';

	let { data } = $props();

	const TH_NOWRAP =
		'whitespace-nowrap border border-border bg-bg-secondary px-2.5 py-1.5 pr-7 text-left font-semibold';
	const TH = 'border border-border bg-bg-secondary px-2.5 py-1.5 pr-7 text-left font-semibold';
	const TD = 'border border-border px-2.5 py-1.5 pr-7 text-left';
	const TD_NOWRAP = 'whitespace-nowrap border border-border px-2.5 py-1.5 pr-7 text-left';

	$effect(() => {
		void data;
		filterState.setSortContext(data.data);
	});

	const list = createListState(() => data, '/api/quantities', '/quantities');
</script>

<svelte:head><title>{data.data.heading}</title></svelte:head>

{#snippet htmlTex(html)}
	{#each htmlTexParts(html) as p}{#if p.tex}<Katex tex={p.s} />{:else}{@html p.s}{/if}{/each}
{/snippet}

<h2 class="mb-4 min-h-[24.95px] text-[1.3rem] leading-[24.95px] text-text">{data.data.heading}</h2>

{#if data.data.items.length || list.extra.length}
	<table class="qty-list-table has-select w-full border-collapse text-lg">
		<colgroup><col class="qty-c1 w-px" /><col class="qty-c2" /></colgroup>
		<thead>
			<tr>
				<th class={TH_NOWRAP}>{ui('detail.quantity', 'Quantity')}</th>
				<th class={TH}>{ui('detail.unit', 'Unit')}</th>
			</tr>
		</thead>
		<tbody data-list-container>
			{#each [...data.data.items, ...list.extra] as q (q.id)}
				{@const selected = selection.getQ().indexOf(q.id) !== -1}
				<tr>
					<td class={TD_NOWRAP}>
						<button
							type="button"
							class="select-check inline"
							aria-pressed={selected}
							aria-label={ui('tooltip.select_mode', 'Select')}
							title={ui('tooltip.select_mode', 'Select')}
							onclick={(e) =>
								selection.toggleId(
									'quantity',
									q.id,
									selection.itemName(q.id, e.currentTarget)
								)}
						>
							<span class="box" aria-hidden="true"></span>
						</button>
						{#if q.symbol}<Katex tex={q.symbol} />{/if}
						<a
							class="text-accent hover:underline"
							href={withSel('/quantity/' + encodeURIComponent(q.id))}
						>{q.name}</a>
					</td>
					<td class={TD}>
						{#if q.default_unit_symbol_latex}<Katex tex={q.default_unit_symbol_latex} />{/if}
						{#if q.default_unit_html}{@render htmlTex(q.default_unit_html)}{/if}
					</td>
				</tr>
			{/each}
		</tbody>
	</table>
	<LoadMoreBar
		pagination={list.pagination}
		nextHref={list.nextHref}
		nextPageHref={list.nextPageHref}
		onloadmore={list.loadMore}
	/>
{:else}
	<p class="text-text">{ui('detail.quantities_no_results', 'No quantities found.')}</p>
{/if}
