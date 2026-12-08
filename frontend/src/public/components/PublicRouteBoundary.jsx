import { Component } from 'react';
import { useLocation } from 'react-router-dom';
import { preserveHtmlOnRenderError } from '../utils/htmlPilot';

class PublicRenderBoundary extends Component {
  state = { navigationKey: this.props.navigationKey, failed: false };

  static getDerivedStateFromProps({ navigationKey }, state) {
    return navigationKey === state.navigationKey ? null : {navigationKey, failed: false};
  }

  static getDerivedStateFromError() {
    return {failed: true};
  }

  componentDidCatch() {
    preserveHtmlOnRenderError(this.props.path, this.props.navigationKey);
  }

  render() {
    if (!this.state.failed) return this.props.children;
    return (
      <main className="hp-p4 hp-native">
        <div className="hp-native-frame hp-native-content">
          <h1>Не удалось загрузить страницу</h1>
          <p><button type="button" className="hp-native-retry" onClick={() => window.location.reload()}>Попробовать ещё раз</button></p>
          <p><a href="/">На главную</a></p>
        </div>
      </main>
    );
  }
}

export default function PublicRouteBoundary({ children }) {
  const { pathname, search, key } = useLocation();
  return <PublicRenderBoundary path={pathname + search} navigationKey={key}>{children}</PublicRenderBoundary>;
}
