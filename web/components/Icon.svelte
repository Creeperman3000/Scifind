<script>
	import { onLucideReady, createIconSvg } from '$lib/ui.js';

	// Render the SVG directly: a global createIcons() scan replaces
	// Svelte-owned nodes and breaks prop-driven swaps like eye/eye-off.
	let { name, size = 16 } = $props();

	/** @type {import('svelte/attachments').Attachment} */
	function icon(node) {
		let alive = true;
		const render = () => {
			if (!alive) return;
			node.replaceChildren();
			const svg = createIconSvg(name, size);
			if (svg) node.appendChild(svg);
		};
		render();
		if (!node.firstChild) onLucideReady(render);
		return () => { alive = false; };
	}
</script>

<span class="icon-host" {@attach icon}></span>
