import { createContext, useContext, useMemo } from 'react';

const PreviewContext = createContext({ enabled: false, browserWindow: null });

export function PublicPreviewProvider({ enabled = false, browserWindow, children }) {
  const inherited = useContext(PreviewContext);
  const value = useMemo(() => ({
    enabled: enabled || inherited.enabled,
    browserWindow: browserWindow || inherited.browserWindow,
  }), [enabled, browserWindow, inherited]);
  return <PreviewContext.Provider value={value}>{children}</PreviewContext.Provider>;
}

export function usePublicPreview() {
  return useContext(PreviewContext).enabled;
}

export function usePublicWindow() {
  return useContext(PreviewContext).browserWindow || globalThis.window;
}
