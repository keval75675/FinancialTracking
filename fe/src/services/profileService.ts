import API from "./api";
import { CurrentUser } from "../app/session";

export interface ProfileForm {
	first_name?: string;
	last_name?: string | null;
	mobile?: string | null;
	currency?: string;
	financial_year_start_month?: number;
}

export interface ChangePasswordResult {
	access_token: string;
	refresh_token: string;
	user: CurrentUser;
}

/** The signed-in user's own profile (/auth/me) and password. */
export const profileService = {
	async getMe(): Promise<CurrentUser> {
		const response = await API.get("/auth/me");
		return response.data;
	},

	/** only the fields that are sent change (the API refuses unknown fields) */
	async updateMe(data: ProfileForm): Promise<CurrentUser> {
		const response = await API.put("/auth/me", data);
		return response.data;
	},

	/** every other session ends - the new tokens are returned */
	async changePassword(current_password: string, new_password: string): Promise<ChangePasswordResult> {
		const response = await API.post("/auth/change-password", { current_password, new_password });
		return response.data;
	},
};
