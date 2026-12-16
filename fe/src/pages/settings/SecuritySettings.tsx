import { FormEvent, useState } from "react";
import { Eye, EyeOff, LockKeyhole } from "lucide-react";
import { saveCurrentUser } from "../../app/session";
import { PasswordRules } from "../../components/auth/PasswordRules";
import { SettingsCard, SettingsLayout } from "../../components/settings/SettingsLayout";
import { Alert, Button, FormField, IconButton, Input } from "../../components/ui";
import { apiErrorMessage } from "../../hooks/useMasterCrud";
import { isPasswordValid } from "../../lib/password";
import { profileService } from "../../services/profileService";
import { notify } from "../../utils/noty";

const empty = { current: "", next: "", confirm: "" };
type Errors = Partial<Record<keyof typeof empty, string>>;

/** Settings → Security: change the password (POST /auth/change-password). Other sessions end; this one gets new tokens. */
export default function SecuritySettings() {
	const [form, setForm] = useState(empty);
	const [errors, setErrors] = useState<Errors>({});
	const [serverError, setServerError] = useState("");
	const [show, setShow] = useState(false);
	const [saving, setSaving] = useState(false);

	const set = (name: keyof typeof empty, value: string) => {
		setForm((prev) => ({ ...prev, [name]: value }));
		if (errors[name]) setErrors((prev) => ({ ...prev, [name]: "" }));
	};

	const submit = async (e: FormEvent) => {
		e.preventDefault();
		const next: Errors = {};
		if (!form.current) next.current = "Enter your current password";
		if (!isPasswordValid(form.next)) next.next = "The new password does not meet the rules below.";
		else if (form.next === form.current) next.next = "Choose a password different from the current one.";
		if (form.confirm !== form.next) next.confirm = "The passwords do not match.";
		setErrors(next);
		setServerError("");
		if (Object.values(next).some(Boolean)) return;

		setSaving(true);
		try {
			const result = await profileService.changePassword(form.current, form.next);
			localStorage.setItem("token", result.access_token);
			localStorage.setItem("refresh_token", result.refresh_token);
			if (result.user) saveCurrentUser(result.user);
			setForm(empty);
			notify.success("Password changed - other devices were signed out");
		} catch (err) {
			setServerError(apiErrorMessage(err, "Could not change the password."));
		} finally {
			setSaving(false);
		}
	};

	const passwordInput = (name: keyof typeof empty, autoComplete: string) => (
		<Input
			type={show ? "text" : "password"}
			autoComplete={autoComplete}
			value={form[name]}
			onChange={(e) => set(name, e.target.value)}
			leftIcon={
				<LockKeyhole
					size={16}
					aria-hidden
				/>
			}
		/>
	);

	return (
		<SettingsLayout
			section='security'
			description='Change your password'
		>
			<SettingsCard
				title='Change password'
				description='You stay signed in here; every other device is signed out'
			>
				<form
					onSubmit={submit}
					noValidate
					className='max-w-xl space-y-4'
				>
					{serverError && (
						<Alert
							tone='danger'
							role='alert'
						>
							{serverError}
						</Alert>
					)}
					<FormField
						label='Current password'
						required
						error={errors.current}
					>
						{passwordInput("current", "current-password")}
					</FormField>
					<FormField
						label='New password'
						required
						error={errors.next}
						labelExtra={
							<IconButton
								icon={show ? EyeOff : Eye}
								label={show ? "Hide passwords" : "Show passwords"}
								size='sm'
								onClick={() => setShow((x) => !x)}
							/>
						}
					>
						{passwordInput("next", "new-password")}
					</FormField>
					<PasswordRules password={form.next} />
					<FormField
						label='Confirm new password'
						required
						error={errors.confirm}
					>
						{passwordInput("confirm", "new-password")}
					</FormField>
					<div className='flex justify-end border-t border-border pt-4'>
						<Button
							type='submit'
							loading={saving}
						>
							Change password
						</Button>
					</div>
				</form>
			</SettingsCard>
		</SettingsLayout>
	);
}
