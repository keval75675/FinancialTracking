import { Navigate } from "react-router-dom";
import { PageLayout, useShell } from "../../components/shell";
import { SettingsMenu } from "../../components/settings/SettingsLayout";

/** /settings - desktop opens the profile (the menu is beside it); phones get the settings list. */
export default function SettingsIndex() {
	const { isDesktop } = useShell();
	if (isDesktop) {
		return (
			<Navigate
				to='/settings/profile'
				replace
			/>
		);
	}
	return (
		<PageLayout
			title='Settings'
			subtitle='Personalise how Finance Tracker looks and works'
		>
			<SettingsMenu phone />
		</PageLayout>
	);
}
