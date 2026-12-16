/**
 * Password rules - the same as the API (be/app/services/auth_service.py PasswordPolicy),
 * so the sign-up form can show what is missing before the request is sent.
 */
export const PASSWORD_MIN_LENGTH = 8;
export const PASSWORD_MAX_LENGTH = 128;

export interface PasswordRule {
	key: "length" | "letter" | "digit" | "spaces";
	label: string;
	ok: boolean;
}

export function checkPassword(password: string): PasswordRule[] {
	return [
		{
			key: "length",
			label: `${PASSWORD_MIN_LENGTH} or more characters`,
			ok: password.length >= PASSWORD_MIN_LENGTH && password.length <= PASSWORD_MAX_LENGTH,
		},
		{ key: "letter", label: "A letter", ok: /[A-Za-z]/.test(password) },
		{ key: "digit", label: "A number", ok: /\d/.test(password) },
		{ key: "spaces", label: "No spaces at the ends", ok: password.length > 0 && password === password.trim() },
	];
}

export const isPasswordValid = (password: string) => checkPassword(password).every((rule) => rule.ok);

/** simple shape check - the API has the final say */
export const isEmail = (value: string) => /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(value.trim());
