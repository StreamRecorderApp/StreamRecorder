import React from 'react';
import Head from '@docusaurus/Head';
import { useBreadcrumbsStructuredData } from '@docusaurus/plugin-content-docs/client';

function canonicalizeItemUrl(url) {
  if (typeof url !== 'string' || url.endsWith('/')) return url;
  const [base, hash = ''] = url.split('#');
  const withSlash = base.endsWith('/') ? base : `${base}/`;
  return hash ? `${withSlash}#${hash}` : withSlash;
}

export default function DocBreadcrumbsStructuredData(props) {
  const structuredData = useBreadcrumbsStructuredData({
    breadcrumbs: props.breadcrumbs,
  });
  const normalized = {
    ...structuredData,
    itemListElement: (structuredData.itemListElement || []).map((item) => ({
      ...item,
      item: canonicalizeItemUrl(item.item),
    })),
  };
  return (
    <Head>
      <script type="application/ld+json">{JSON.stringify(normalized)}</script>
    </Head>
  );
}
