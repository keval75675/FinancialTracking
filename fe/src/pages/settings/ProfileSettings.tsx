import { FormEvent, useEffect, useState } from "react";
import { Mail, Phone, UserRound } from "lucide-react";
import { readCurrentUser, saveCurrentUser } from "../../app/session";
import { SettingsCard, SettingsLayout } from "../../components/settings/SettingsLayout";
import { Avatar, Button, FormField, Input } from "../../components/ui";
import { apiErrorMessage } from "../../hooks/useMasterCrud";
import { profileService } from "../../services/profileService";
import { notify } from "../../utils/noty";

interface Form {
	first_name: string;
	last_name: string;
	mobile: string;
}

const toForm = (user: { first_name?: string; last_name?: string; mobile?: string | null }): Form => ({
	first_name: user.first_name || "",
	last_name: user.last_name || "",
	mobile: user.mobile || "",
});

const icon = (Icon: typeof Mail) => (
	<Icon
		size={16}
		aria-hidden
	/>
);

/** Settings → Profile: name and mobile (GET / PUT /auth/me). The email is the sign-in name and cannot change here. */
export default function ProfileSettings() {
	const [user, setUser] = useState(readCurrentUser);
	const [form, setForm] = useState<Form>(() => toForm(readCurrentUser()));
	const [error, setError] = useState("");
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
	const name = [form.first_name, form.last_name].filter(Boolean).join(" ") || user.email;

	const submit = async (e: FormEvent) => {
		e.preventDefault();
		if (!form.first_name.trim()) {
			setError("First name is required");
			return;
		}
		setSaving(true);
		try {
			const saved = await profileService.updateMe({
				first_name: form.first_name.trim(),
				last_name: form.last_name.trim() || null,
				mobile: form.mobile.trim() || null,
			});
			saveCurrentUser(saved);
			setUser(saved);
			setForm(toForm(saved));
			notify.success("Profile saved");
		} catch (err) {
			notify.error(apiErrorMessage(err, "Could not save the profile."));
		} finally {
			setSaving(false);
		}
	};

	return (
		<SettingsLayout
			section='profile'
			description='Your name and contact'
		>
			<SettingsCard
				title='Profile'
				description='Shown in the header and on your reports'
			>
				<form
					onSubmit={submit}
					noValidate
					className='space-y-5'
				>
					<div className='flex items-center gap-4'>
						<Avatar
							name={name}
							size='lg'
						/>
						<div className='min-w-0'>
							<div className='truncate font-display text-lg font-semibold text-fg'>{name}</div>
							{user.role?.name && <div className='text-[13px] text-muted'>{user.role.name}</div>}
						</div>
					</div>
					<div className='grid grid-cols-1 gap-4 sm:grid-cols-2'>
						<FormField
							label='First name'
							required
							error={error}
						>
							<Input
								value={form.first_name}
								autoComplete='given-name'
								leftIcon={icon(UserRound)}
								onChange={(e) => {
									setForm({ ...form, first_name: e.target.value });
									if (error) setError("");
								}}
							/>
						</FormField>
						<FormField label='Last name'>
							<Input
								value={form.last_name}
								autoComplete='family-name'
								onChange={(e) => setForm({ ...form, last_name: e.target.value })}
							/>
						</FormField>
						<FormField
							label='Email'
							hint='Used to sign in - ask an administrator to change it'
						>
							<Input
								value={user.email || ""}
								disabled
								leftIcon={icon(Mail)}
							/>
						</FormField>
						<FormField label='Mobile'>
							<Input
								type='tel'
								value={form.mobile}
								autoComplete='tel'
								leftIcon={icon(Phone)}
								onChange={(e) => setForm({ ...form, mobile: e.target.value })}
							/>
						</FormField>
					</div>
					<div className='flex justify-end gap-2 border-t border-border pt-4'>
						<Button
							variant='secondary'
							disabled={!dirty || saving}
							onClick={() => {
								setForm(toForm(user));
								setError("");
							}}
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
