import { FormEvent, useEffect, useState } from "react";
import dayjs from "dayjs";
import { readCurrentUser, saveCurrentUser } from "../../app/session";
import { SettingsCard, SettingsLayout } from "../../components/settings/SettingsLayout";
import { Button, FormField, Select } from "../../components/ui";
import { apiErrorMessage } from "../../hooks/useMasterCrud";
import { rangeForPeriod } from "../../lib/dateRanges";
import { formatMoney } from "../../lib/format";
import { profileService } from "../../services/profileService";
import { useTheme } from "../../theme";
import { notify } from "../../utils/noty";

export const CURRENCIES = [
	{ value: "INR", label: "INR - Indian Rupee (₹)" },
	{ value: "USD", label: "USD - US Dollar ($)" },
	{ value: "EUR", label: "EUR - Euro (€)" },
	{ value: "GBP", label: "GBP - British Pound (£)" },
	{ value: "AED", label: "AED - UAE Dirham" },
	{ value: "SGD", label: "SGD - Singapore Dollar" },
	{ value: "AUD", label: "AUD - Australian Dollar" },
	{ value: "CAD", label: "CAD - Canadian Dollar" },
	{ value: "JPY", label: "JPY - Japanese Yen (¥)" },
	{ value: "CHF", label: "CHF - Swiss Franc" },
];

const MONTHS = Array.from({ length: 12 }, (_, i) => ({ value: String(i + 1), label: dayjs().month(i).format("MMMM") }));

interface Form {
	currency: string;
	fyStart: string;
}

const toForm = (user: { currency?: string; financial_year_start_month?: number }): Form => ({
	currency: (user.currency || "INR").toUpperCase(),
	fyStart: String(user.financial_year_start_month || 4),
});

/** Settings → Region & currency: the currency of every amount and the first month of the financial year (PUT /auth/me). */
export default function RegionSettings() {
	const { prefs } = useTheme();
	const [user, setUser] = useState(readCurrentUser);
	const [form, setForm] = useState<Form>(() => toForm(readCurrentUser()));
	const [saving, setSaving] = useState(false);

	useEffect(() => {
		let alive = true;
		profileService
			.getMe()
			.then((me) => {
				if (!alive) return;
				setUser(me);
				setForm(toForm(me));
			})
			.catch(() => {
				// the stored profile is shown
			});
		return () => {
			alive = false;
		};
	}, []);

	const dirty = JSON.stringify(form) !== JSON.stringify(toForm(user));
	const currencies = CURRENCIES.some((c) => c.value === form.currency)
		? CURRENCIES
		: [{ value: form.currency, label: form.currency }, ...CURRENCIES];
	const fy = rangeForPeriod("currentFY", new Date(), Number(form.fyStart));
	const sample = (compact: boolean) => formatMoney(1234567.5, { currency: form.currency, numberFormat: prefs.numberFormat, compact });

	const submit = async (e: FormEvent) => {
		e.preventDefault();
		setSaving(true);
		try {
			const saved = await profileService.updateMe({ currency: form.currency, financial_year_start_month: Number(form.fyStart) });
			saveCurrentUser(saved);
			setUser(saved);
			setForm(toForm(saved));
			notify.success("Region settings saved");
		} catch (err) {
			notify.error(apiErrorMessage(err, "Could not save the region settings."));
		} finally {
			setSaving(false);
		}
	};

	return (
		<SettingsLayout
			section='region'
			description='Currency and financial year'
		>
			<SettingsCard
				title='Region & currency'
				description='Used for every amount, the reports and the "this financial year" filters'
			>
				<form
					onSubmit={submit}
					className='space-y-5'
				>
					<div className='grid grid-cols-1 gap-4 sm:grid-cols-2'>
						<FormField label='Currency'>
							<Select
								value={form.currency}
								onChange={(e) => setForm({ ...form, currency: e.target.value })}
								options={currencies}
							/>
						</FormField>
						<FormField label='Financial year starts in'>
							<Select
								value={form.fyStart}
								onChange={(e) => setForm({ ...form, fyStart: e.target.value })}
								options={MONTHS}
							/>
						</FormField>
					</div>

					<dl
						className='grid grid-cols-1 gap-3 rounded-2xl bg-surface-2/60 p-4 text-sm sm:grid-cols-3'
						data-testid='region-preview'
					>
						<div>
							<dt className='text-xs text-muted'>Amounts</dt>
							<dd className='num mt-0.5 font-semibold text-fg'>{sample(false)}</dd>
						</div>
						<div>
							<dt className='text-xs text-muted'>Short form</dt>
							<dd className='num mt-0.5 font-semibold text-fg'>{sample(true)}</dd>
						</div>
						<div>
							<dt className='text-xs text-muted'>This financial year</dt>
							<dd className='num mt-0.5 font-semibold text-fg'>
								{dayjs(fy.from).format("MMM YYYY")} – {dayjs(fy.to).format("MMM YYYY")}
							</dd>
						</div>
					</dl>

					<div className='flex justify-end gap-2 border-t border-border pt-4'>
						<Button
							variant='secondary'
							disabled={!dirty || saving}
							onClick={() => setForm(toForm(user))}
						>
							Cancel
						</Button>
						<Button
							type='submit'
							loading={saving}
							disabled={!dirty}
						>
							Save changes
						</Button>
					</div>
				</form>
			</SettingsCard>
		</SettingsLayout>
	);
}
