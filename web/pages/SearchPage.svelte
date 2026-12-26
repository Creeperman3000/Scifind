<script>
	import { ui } from '$lib/core.svelte.js';
	import { filterState } from '$lib/filters.svelte.js';
	import { createListState } from '$lib/list.svelte.js';
	import FormulaCard from '$components/FormulaCard.svelte';
	import LoadMoreBar from '$components/LoadMoreBar.svelte';

	let { data } = $props();
	const GRID = [
		'formula-grid grid grid-cols-[repeat(auto-fill,minmax(280px,1fr))] gap-4',
		'[&>*]:[content-visibility:auto] [&>*]:[contain-intrinsic-size:auto_160px]'
	].join(' ');
	const HEADING = 'mb-4 min-h-[24.95px] text-[1.3rem] leading-[24.95px] text-text';
	function onDataUpdate() {
		filterState.setSortContext(data.data);
	}
	$effect(onDataUpdate);
	const q = $derived(data.data.query);
	const list = createListState(() => data, '/api/search', '/search');
</script>

<svelte:head><title>{ui('search.title', 'Search')}</title></svelte:head>

{#if q}
	<h2 class={HEADING}>{ui('search.results_for', 'Search results for')} "{q}"</h2>

	{#if data.data.items.length || list.extra.length}
		<div class={GRID}>
			{#each [...data.data.items, ...list.extra] as r (r.kind + ':' + r.id)}
				<FormulaCard
					kind={r.kind}
					id={r.id}
					href={r.href}
					latex={r.latex}
					symbol={r.symbol}
					name={r.name}
					relation={r.relation}
				/>
			{/each}
		</div>
		<LoadMoreBar
			pagination={list.pagination}
			nextHref={list.nextHref}
			nextPageHref={list.nextPageHref}
			onloadmore={list.loadMore}
		/>
	{:else}
		<p class="text-text">{ui('search.no_results', 'No results.')}</p>
	{/if}
{:else}
	<h2 class={HEADING}>{ui('search.title', 'Search')}</h2>
	<p class="text-text">{ui('search.type_query', 'Type a query in the search bar above.')}</p>
{/if}
