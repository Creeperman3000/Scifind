<script>
	import { getJSON, showToast } from '$lib/core.svelte.js';
	import Katex from './Katex.svelte';
	import Icon from './Icon.svelte';

	const SEARCH_INPUT =
		'text-field w-full rounded-sm border border-border bg-bg px-2 py-1 text-sm';
	const FILTER_BTN = [
		'filter-btn inline-flex cursor-pointer items-center justify-center rounded-sm',
		'border-0 bg-transparent p-0.5 leading-none text-text hover:bg-bg-secondary'
	].join(' ');
	const RESULT_ROW = [
		'qty-result flex cursor-pointer items-center gap-1.5 rounded-sm px-2 py-1',
		'text-sm text-text transition-colors duration-[120ms] hover:bg-bg-secondary',
		'focus-visible:outline-none'
	].join(' ');
	const RESULT_NAME = [
		'qty-result-name ml-auto min-w-0 text-right text-sm text-text-secondary',
		'[word-break:break-word]'
	].join(' ');

	let sections = $state([]);
	let searchPlaceholder = $state('');
	let noResults = $state('');
	let loaded = $state(false);
	let query = $state('');
	let collapsed = $state({});

	getJSON('/api/create/token-sidebar')
		.then((data) => {
			sections = data.sections || [];
			searchPlaceholder = data.search_placeholder || '';
			noResults = data.no_results || '';
			loaded = true;
		})
		.catch((e) => showToast(e.message || 'Failed to load tokens', 'error'));

	function matches(item) {
		const q = query.toLowerCase().trim();
		return !q || (item.search || '').includes(q);
	}

	function visibleCount(section) {
		return section.items.filter(matches).length;
	}

	function insert(item) {
		window.dispatchEvent(new CustomEvent('sf:insert-token', { detail: item.insert }));
	}
	function toggleSection(id) {
		collapsed = { ...collapsed, [id]: !collapsed[id] };
	}
	function onResultKeydown(e, item) {
		if (e.key === 'Enter' || e.key === ' ') {
			e.preventDefault();
			insert(item);
		}
	}
</script>

<div class="filter-qty-search-wrap relative mb-2">
	<input
		type="text"
		class={SEARCH_INPUT}
		id="token-search"
		placeholder={searchPlaceholder}
		autocomplete="off"
		bind:value={query}
	/>
</div>

<div class="token-sidebar mt-1 flex flex-col gap-3">
	{#each sections as section (section.id)}
		<div class="section-label-row my-3 mb-1.5 flex flex-wrap items-center justify-between gap-1">
			<div class="section-label m-0 text-xs tracking-[0.05em] text-text-secondary">
				{section.label}
			</div>
			<div class="filter-buttons flex flex-wrap justify-end">
				<button
					class={FILTER_BTN}
					type="button"
					onclick={() => toggleSection(section.id)}
				>
					<span class="token-section-icon inline-flex">
						<Icon
							name={collapsed[section.id] ? 'chevron-down' : 'chevron-up'}
							size={16}
						/>
					</span>
				</button>
			</div>
		</div>
		<div
			class="token-list flex flex-col gap-1"
			id={section.id}
			data-collapsed={collapsed[section.id] ? '1' : '0'}
		>
			{#each section.items as item (item.kind + ':' + item.id)}
				{#if matches(item)}
					<div
						class={RESULT_ROW}
						role="option"
						aria-selected="false"
						tabindex="0"
						data-kind={item.kind}
						data-insert={item.insert}
						data-search={item.search}
						onclick={() => insert(item)}
						onkeydown={(e) => onResultKeydown(e, item)}
					>
						<span class="qty-result-sym shrink-0 font-semibold">
							{#if item.latex}<Katex tex={item.latex} />{/if}
						</span><span class={RESULT_NAME}>{item.name}</span>
					</div>
				{/if}
			{/each}
		</div>
		{#if loaded && !collapsed[section.id] && visibleCount(section) === 0}
			<div class="token-empty text-sm italic text-text-secondary" style="display: block">
				{noResults}
			</div>
		{/if}
	{/each}
</div>
