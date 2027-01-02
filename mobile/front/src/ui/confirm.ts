import { Alert, Platform } from 'react-native';

/** Asks before something that cannot be undone. */
export const confirm = (title: string, text: string, yes: string, run: () => void) => {
  if (Platform.OS === 'web') { if (window.confirm(`${title}\n${text}`)) run(); return; }
  Alert.alert(title, text, [{ text: 'Non', style: 'cancel' }, { text: yes, style: 'destructive', onPress: run }]);
};
