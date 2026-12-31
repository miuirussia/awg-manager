import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/svelte';
import { get } from 'svelte/store';
import type { SubscriptionGroup } from '$lib/types';
import { api } from '$lib/api/client';
import { m } from '$lib/i18n';
import { subscriptionGroupsStore } from '$lib/stores/subscriptions';

const group = {
	id: 'g1',
	label: 'Европа',
	tag: 'agg-g1',
	mode: 'selector',
	useSubscriptionIds: [],
	enabled: true,
	memberCount: 2,
	members: [],
} as unknown as SubscriptionGroup;

vi.mock('$app/navigation', () => ({ goto: vi.fn() }));

import ServerGroupsSection from './table/ServerGroupsSection.svelte';
import { outboundReferenced } from '$lib/stores/outboundReferenced';

const refused = () =>
	Promise.reject(
		Object.assign(new Error('tunnel_referenced'), {
			details: { tunnelId: 'g1', deviceProxy: true, routerRules: [], routerOther: [] },
		}),
	);

describe('сводная группа, которую использует прокси', () => {
	beforeEach(() => {
		outboundReferenced.close();
		subscriptionGroupsStore.applyMutationResponse([group]);
		render(ServerGroupsSection, { props: { subscriptions: [], query: '' } });
	});
	afterEach(() => {
		vi.restoreAllMocks();
		outboundReferenced.close();
	});

	it('отказ в удалении открывает окно со ссылками', async () => {
		vi.spyOn(api, 'deleteSubscriptionGroup').mockImplementation(refused);
		await fireEvent.click(screen.getByRole('button', { name: m.tunnels_row_menu() }));
		await fireEvent.click(screen.getByRole('menuitem', { name: m.common_delete() }));
		await fireEvent.click(await screen.findByRole('button', { name: m.common_delete() }));

		await waitFor(() => expect(get(outboundReferenced)?.entityLabel).toBe('Сводная группа'));
		expect(get(outboundReferenced)?.name).toBe('Европа');
		expect(get(outboundReferenced)?.details.deviceProxy).toBe(true);
	});

	it('отказ в сохранении открывает то же окно, код ошибки в форму не попадает', async () => {
		vi.spyOn(api, 'updateSubscriptionGroup').mockImplementation(refused);
		await fireEvent.click(screen.getByRole('button', { name: m.tunnels_row_menu() }));
		await fireEvent.click(screen.getByRole('menuitem', { name: m.common_edit() }));
		await fireEvent.click(await screen.findByRole('button', { name: m.common_save() }));

		await waitFor(() => expect(get(outboundReferenced)?.name).toBe('Европа'));
		expect(screen.queryByText('tunnel_referenced')).toBeNull();
	});

	it('отказ в выключении открывает окно со ссылками и сохраняет состояние переключателя', async () => {
		const update = vi.spyOn(api, 'updateSubscriptionGroup').mockImplementation(refused);
		const toggle = screen.getByRole('checkbox', { name: group.label });
		await fireEvent.click(toggle);

		await waitFor(() => expect(get(outboundReferenced)?.name).toBe(group.label));
		expect(update).toHaveBeenCalledWith(group.id, { enabled: false });
		expect((toggle as HTMLInputElement).checked).toBe(true);
	});
});
