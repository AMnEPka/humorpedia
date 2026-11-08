import { useLayoutEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { useDesignPilot } from './DesignPilot';

// The portal container never changes. Moving its owned host between layout
// anchors preserves RatingCard state and subscriptions across breakpoints.
export default function PersonSupplement({ children }) {
  const { railTarget } = useDesignPilot();
  const anchor = useRef(null);
  const [host, setHost] = useState(null);

  useLayoutEffect(() => {
    const element = anchor.current.ownerDocument.createElement('div');
    element.className = 'hp-p4-person-supplement-host';
    anchor.current.appendChild(element);
    setHost(element);
    return () => element.remove();
  }, []);

  useLayoutEffect(() => {
    if (!host) return undefined;
    const media = anchor.current.ownerDocument.defaultView.matchMedia?.('(min-width: 1024px)');
    const place = () => {
      const target = media?.matches && railTarget?.isConnected ? railTarget : anchor.current;
      target.appendChild(host);
    };
    place();
    if (media?.addEventListener) media.addEventListener('change', place);
    else media?.addListener?.(place);
    return () => {
      if (media?.removeEventListener) media.removeEventListener('change', place);
      else media?.removeListener?.(place);
    };
  }, [host, railTarget]);

  return <div ref={anchor} className="hp-p4-person-supplement-anchor">
    {host && createPortal(<div className="hp-p4-person-supplement">{children}</div>, host)}
  </div>;
}
