<script>
	import { ui } from '$lib/core.svelte.js';
	import Katex from './Katex.svelte';

	let {
		symbolLatex = '',
		name = '',
		kindLabel = '',
		crumbs = [],
		tailHref = null,
		tailName = null,
		dimLatex = '',
		difficulty = null,
		base = '/quantities'
	} = $props();

	const TITLE = [
		'text-[1.3rem] mb-4 leading-[24.95px] min-h-[24.95px] text-text',
		'[&_.katex]:inline-block [&_.katex]:h-[1em] [&_.katex]:overflow-visible',
		'[&_.katex]:align-baseline [&_.katex]:text-[1.106em] [&_.katex]:leading-none'
	].join(' ');
	const DESC = [
		'detail-desc mb-4 whitespace-pre-line [overflow-wrap:anywhere]',
		'italic text-text-secondary text-lg'
	].join(' ');
	const CRUMB = 'text-text-secondary hover:text-accent';
</script>

<h2 class={TITLE}>
	{#if symbolLatex}<Katex tex={symbolLatex} />{' '}{/if}{name}
</h2>
<div class={DESC}>{kindLabel}</div>
{#if crumbs.length || tailHref}
	<div class="breadcrumb-bar text-md text-text-secondary mb-3 py-1.5 overflow-visible">
		{#each crumbs as crumb, i (crumb.id)}
			{#if i > 0}{' > '}{/if}<a
				class={CRUMB}
				href="{base}?topics={encodeURIComponent(crumb.id)}"
			>{crumb.name}</a>
		{/each}
		{#if tailHref}
			{#if crumbs.length}{' > '}{/if}<a class={CRUMB} href={tailHref}>{tailName}</a>
		{/if}
	</div>
{/if}
{#if dimLatex || difficulty != null}
	<div class="detail-meta text-md text-text-secondary mb-4 [&_.katex]:inline-block [&_.katex]:align-baseline">
		{#if dimLatex}
			<span class="block mb-0.5 leading-[1.4]">
				{ui('detail.dimensions', 'Dimensions')}: <Katex tex={dimLatex} />
			</span>
		{/if}
		{#if difficulty != null}
			<span class="block mb-0.5 leading-[1.4]">
				{ui('detail.difficulty', 'Difficulty')}: {difficulty}/10
			</span>
		{/if}
	</div>
{/if}
