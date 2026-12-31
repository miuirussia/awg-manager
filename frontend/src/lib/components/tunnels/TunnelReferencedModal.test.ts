import { describe, it, expect, vi } from 'vitest';
import { render, screen } from '@testing-library/svelte';
import { tick } from 'svelte';
import type { TunnelReferencedError } from '$lib/types';

vi.mock('$app/navigation', () => ({ goto: vi.fn() }));

import TunnelReferencedModal from './TunnelReferencedModal.svelte';
import { m } from '$lib/i18n';

// Правило TProxy и ссылка из FakeIP-слота — обе плоскости в одной модалке.
const details = {
	routerRules: [1],
	routerOther: ['[fakeip] route.rules[0]'],
} as unknown as TunnelReferencedError;

describe('TunnelReferencedModal', () => {
	it('ссылка на каждую плоскость', () => {
		render(TunnelReferencedModal, { props: { open: true, details, onclose: () => {} } });
		const hrefs = screen.queryAllByRole('link').map((a) => a.getAttribute('href'));
		expect(hrefs).toEqual(['/routing?tab=singbox', '/routing?tab=fakeip']);
	});
});

it('называет подписки и туннели sing-box, идущие через выход', async () => {
	render(TunnelReferencedModal, {
		props: {
			open: true,
			onclose: () => {},
			details: {
				tunnelId: 'x', deviceProxy: false, routerRules: null, routerOther: null,
				subscriptions: ['Провайдер', 'Запас'], singboxTunnels: ['nl-1'],
			} as TunnelReferencedError,
		},
	});
	await tick();
	expect(screen.getByText(m.tunnels_referenced_subscriptions({ names: 'Провайдер, Запас' }))).toBeTruthy();
	expect(screen.getByText(m.tunnels_referenced_singbox_tunnels({ names: 'nl-1' }))).toBeTruthy();
});
