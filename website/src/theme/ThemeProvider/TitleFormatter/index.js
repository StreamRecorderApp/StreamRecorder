import React from 'react';
import { TitleFormatterProvider } from '@docusaurus/theme-common/internal';

function formatter(params) {
  const { title, siteTitle, defaultFormatter } = params;
  const trimmedTitle = title?.trim();
  if (!trimmedTitle || trimmedTitle === siteTitle) {
    return siteTitle;
  }
  if (trimmedTitle.includes(siteTitle)) {
    return trimmedTitle;
  }
  const withSiteName = defaultFormatter(params);
  return withSiteName.length <= 60 ? withSiteName : trimmedTitle;
}

export default function ThemeProviderTitleFormatter({ children }) {
  return (
    <TitleFormatterProvider formatter={formatter}>{children}</TitleFormatterProvider>
  );
}
