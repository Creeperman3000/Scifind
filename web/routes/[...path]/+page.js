import { error, redirect } from '@sveltejs/kit';
import { getJSON, urlOverride } from '$lib/core.svelte.js';

const VIEWS = ['formulas', 'quantities', 'search', 'create'];
const DETAILS = ['formula', 'quantity', 'constant', 'unit'];

export async function load(event) {
	event.depends('app:sel');
	const parts = (event.params.path || '').split('/').filter(Boolean);
	const [head, id] = parts;

	if (head === 'base-units' && parts.length === 1) redirect(307, '/quantities?base_only=1');

	if (DETAILS.includes(head) && parts.length === 2) {
		try {
			const payload = await getJSON('/api/' + head + '/' + encodeURIComponent(id));
			return { kind: head, payload };
		} catch (e) {
			error(e.status || 500, e.message || 'Failed to load ' + head);
		}
	}

	if (VIEWS.includes(head) && parts.length === 1) {
		if (head === 'create') return { kind: 'create' };
		const url = urlOverride() || event.url;
		const qs = url.searchParams.toString();
		try {
			return {
				kind: head,
				view: head,
				query: qs,
				data: await getJSON('/api/' + head + (qs ? '?' + qs : ''))
			};
		} catch (e) {
			error(e.status || 500, e.message || 'Failed to load ' + head);
		}
	}

	error(404, 'Not found');
}
