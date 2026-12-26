<script>
	import { ui } from '$lib/core.svelte.js';

	// data-load-more markers are probed by the shortcuts engine.
	let { pagination, nextHref, nextPageHref, onloadmore } = $props();

	const LOAD_MORE_BTN = [
		'load-more-btn btn-primary inline-grid cursor-pointer justify-items-center',
		'whitespace-nowrap rounded-lg px-6 py-[10px] text-xl font-semibold',
		'transition-colors duration-[120ms] [&[data-loading]]:pointer-events-none',
		'[&[data-loading]]:opacity-60 [&[data-loading]_[data-lm-busy]]:visible',
		'[&[data-loading]_[data-lm-idle]]:invisible'
	].join(' ');

	let busy = $state(false);

	async function loadMore(e) {
		e.preventDefault();
		if (busy) return;
		busy = true;
		try {
			await onloadmore?.(nextHref);
		} finally {
			busy = false;
		}
	}
</script>

{#if pagination && pagination.total}
	<div class="load-more-bar my-5 mb-2 flex flex-col items-center gap-2" data-load-more>
		<div class="load-more-info text-sm text-text-secondary">
			{Math.min(pagination.page * pagination.per_page, pagination.total)} / {pagination.total}
		</div>
		{#if pagination.page < pagination.total_pages}
			<a
				class={LOAD_MORE_BTN}
				style="display:inline-grid"
				href={nextPageHref || nextHref}
				data-load-more-btn
				data-loading={busy ? '1' : undefined}
				onclick={loadMore}
			>
				<span class="[grid-area:1/1]" data-lm-idle>{ui('list.load_more', 'Load more')}</span>
				<span class="invisible [grid-area:1/1]" data-lm-busy hidden={!busy}>
					{ui('list.loading', 'Loading…')}
				</span>
			</a>
		{/if}
	</div>
{/if}
