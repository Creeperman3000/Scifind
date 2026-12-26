<script>
	import Katex from './Katex.svelte';
	import { descriptionParas, htmlTexParts } from '$lib/ui.js';

	let { text = '' } = $props();
	const paras = $derived(descriptionParas(text));
	const P_CLASS = [
		'detail-desc mb-1.5 whitespace-pre-line text-lg italic',
		'text-text-secondary [overflow-wrap:anywhere] last:mb-4'
	].join(' ');
</script>

{#if paras.length}
	<div class="detail-desc-list">
		{#each paras as para}
			<p class={P_CLASS}>{#each htmlTexParts(para) as p}{#if p.tex}<Katex tex={p.s} />{:else}{p.s}{/if}{/each}</p>
		{/each}
	</div>
{/if}
