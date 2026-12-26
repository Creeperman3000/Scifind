<script>
	import { ui } from '$lib/core.svelte.js';
	import { onKatexReady, wrapSymbolInLatex } from '$lib/ui.js';
	import { withSel } from '$lib/selection.svelte.js';
	import DetailHeader from '$components/DetailHeader.svelte';
	import FormulaCard from '$components/FormulaCard.svelte';
	import Katex from '$components/Katex.svelte';
	import DescriptionParas from '$components/DescriptionParas.svelte';

	let { data } = $props();
	const c = $derived(data.constant);
	let boxEl = $state(null);

	const TH = 'border border-border bg-bg-secondary px-2.5 py-1.5 pr-7 text-left font-semibold';
	const TH_NOWRAP =
		'whitespace-nowrap border border-border bg-bg-secondary px-2.5 py-1.5 pr-7 text-left font-semibold';
	const TD = 'border border-border px-2.5 py-1.5 pr-7 text-left';
	const TD_NOWRAP = 'whitespace-nowrap border border-border px-2.5 py-1.5 pr-7 text-left';
	const GRID = [
		'formula-grid grid grid-cols-[repeat(auto-fill,minmax(280px,1fr))] gap-4',
		'[&>*]:[content-visibility:auto] [&>*]:[contain-intrinsic-size:auto_160px]'
	].join(' ');
	const BOX = [
		'formula-box constant-box relative my-3 overflow-hidden rounded-lg',
		'bg-bg-secondary px-10 py-6 text-center text-[1.4em]'
	].join(' ');
	const relationLabel = (f) =>
		f.relation_type ? ui('relation.' + f.relation_type, f.relation_type) : '';

	/* Hide trailing decimals until the box fits, then fade them via a mask anchored at the mantissa's right edge. */
	function layoutConstantBox(box) {
		const val = box.querySelector('.const-value');
		if (!val) return;
		const decs = Array.from(val.querySelectorAll('.cv-dec'));
		const dot = val.querySelector('.cv-dot');
		if (!decs.length && !dot) return;
		decs.forEach((sp) => (sp.style.display = ''));
		if (dot) dot.style.display = '';
		val.style.maskImage = val.style.webkitMaskImage = '';
		const vis = decs.slice();
		let guard = decs.length + 1;
		while (box.scrollWidth > box.clientWidth && vis.length && guard-- > 0) {
			vis.pop().style.display = 'none';
		}
		if (dot) dot.style.display = vis.length ? '' : 'none';
		const anchor = vis.length
			? vis[vis.length - 1]
			: dot && dot.style.display !== 'none'
				? dot
				: val.querySelector('.cv-int');
		if (!anchor) return;
		const vRect = val.getBoundingClientRect();
		const mantEnd = anchor.getBoundingClientRect().right - vRect.left;
		if (!vRect.width || mantEnd <= 0) return;
		const fadeW = Math.max(40, Math.min(mantEnd * 0.25, 160));
		const solid = Math.max(mantEnd - fadeW, 0);
		let grad =
			'linear-gradient(90deg, #000 0, #000 ' +
			solid.toFixed(1) +
			'px, transparent ' +
			(mantEnd + 1).toFixed(1) +
			'px';
		const timesEl = val.querySelector('.cv-times');
		if (timesEl) {
			const stop = Math.max(
				timesEl.getBoundingClientRect().left - vRect.left - 1,
				mantEnd + 1
			).toFixed(1);
			grad += ', #000 ' + stop + 'px';
		}
		val.style.webkitMaskImage = val.style.maskImage = grad + ')';
	}

	function recheck() {
		requestAnimationFrame(
			() => requestAnimationFrame(() => boxEl && layoutConstantBox(boxEl))
		);
	}

	$effect(() => {
		void data.value_latex;
		void data.unit_symbol_latex;
		void c.symbol;
		if (!boxEl) return;
		const box = boxEl;
		const run = () => layoutConstantBox(box);
		run();
		onKatexReady(recheck);
		if (document.fonts && document.fonts.ready) document.fonts.ready.then(recheck);
		const ro = new ResizeObserver(run);
		ro.observe(box);
		window.addEventListener('resize', run);
		return () => {
			ro.disconnect();
			window.removeEventListener('resize', run);
		};
	});
</script>

<svelte:head><title>{c.name}</title></svelte:head>

<DetailHeader
	symbolLatex={wrapSymbolInLatex(c.symbol)}
	name={c.name}
	kindLabel={ui('detail.constant', 'Constant')}
	crumbs={c.breadcrumbs || []}
	tailHref={c.related_quantity_id
		? withSel('/quantity/' + encodeURIComponent(c.related_quantity_id))
		: null}
	tailName={c.quantity_name_localized}
	dimLatex={data.dim_latex}
	difficulty={c.difficulty}
/>

{#if data.display}
	<div class={BOX} bind:this={boxEl}>
		<div class="constant-eqn inline-flex items-baseline whitespace-nowrap text-[1.2em] leading-[1.2]">
			{#if c.symbol}<Katex tex={c.symbol} />{/if}
			<span class="cv-eq mx-[0.45em] mb-0 ml-[0.3em] text-text-secondary">=</span>
			<span class="const-value leading-[1.1]"><Katex tex={data.value_latex} fit /></span>
			{#if data.unit_symbol_latex}
				<span class="const-unit ml-[0.35em] text-[1em]">
					<Katex tex={data.unit_symbol_latex} />
				</span>
			{/if}
		</div>
	</div>
{/if}

<DescriptionParas text={c.description} />

{#if data.units && data.units.length}
	<div class="detail-section mb-5">
		<h3 class="mb-2 text-[1rem] tracking-[0.05em] text-text-secondary">
			{ui('detail.units', 'Units')}
		</h3>
		<table class="units-table value-units-table w-full border-collapse text-lg">
			<colgroup><col class="value-c1 w-[40%]" /><col class="value-c2" /><col class="value-c3 w-[130px]" /></colgroup>
			<thead>
				<tr>
					<th class={TH}>{ui('detail.value', 'Value')}</th>
					<th class={TH}>{ui('detail.unit', 'Unit')}</th>
					<th class={TH_NOWRAP}>{ui('detail.system', 'System')}</th>
				</tr>
			</thead>
			<tbody>
				{#each data.units as u, i (i)}
					<tr>
						<td class={TD}><Katex tex={u.value_latex} /></td>
						<td class={TD}><Katex tex={u.symbol_latex} /> {@html u.name_html}</td>
						<td class={TD_NOWRAP}>{u.system || ui('unit.system_any', 'any')}</td>
					</tr>
				{/each}
			</tbody>
		</table>
	</div>
{/if}

{#if data.formulas && data.formulas.length}
	<div class="detail-section mb-5">
		<h3 class="mb-2 text-[1rem] tracking-[0.05em] text-text-secondary">
			{ui('detail.formulas_with_constant', 'Appears in formulas')}
		</h3>
		<div class={GRID}>
			{#each data.formulas as f (f.id)}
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

{#if data.links && data.links.length}
	<div class="detail-section mb-5">
		<h3 class="mb-2 text-[1rem] tracking-[0.05em] text-text-secondary">
			{ui('detail.links', 'Links')}
		</h3>
		<ol class="link-list list-decimal pl-[22px]">
			{#each data.links as url (url)}
				<li class="py-1 text-text-secondary">
					{#if url.startsWith('http://') || url.startsWith('https://')}
						<a
							href={url}
							target="_blank"
							rel="noopener noreferrer"
							class="break-all text-accent"
						>{url}</a>
					{:else}
						{url}
					{/if}
				</li>
			{/each}
		</ol>
	</div>
{/if}
