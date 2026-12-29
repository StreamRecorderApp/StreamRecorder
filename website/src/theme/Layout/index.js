import React from 'react';
import clsx from 'clsx';
import ErrorBoundary from '@docusaurus/ErrorBoundary';
import {
  PageMetadata,
  SkipToContentFallbackId,
  ThemeClassNames,
} from '@docusaurus/theme-common';
import { useLocation } from '@docusaurus/router';
import useDocusaurusContext from '@docusaurus/useDocusaurusContext';
import Head from '@docusaurus/Head';
import SkipToContent from '@theme/SkipToContent';
import AnnouncementBar from '@theme/AnnouncementBar';
import Navbar from '@theme/Navbar';
import Footer from '@theme/Footer';
import LayoutProvider from '@theme/Layout/Provider';
import ErrorPageContent from '@theme/ErrorPageContent';
import styles from './styles.module.css';

const THIN_PATH = /\/(search|blog\/archive|blog\/authors|blog\/tags)(\/|$)/;

function normalizePath(pathname) {
  return (pathname || '/').replace(/^\/StreamRecorder/, '') || '/';
}

function thinDescription(path, isEs) {
  if (path.includes('/search')) {
    return isEs
      ? 'Página interna de búsqueda y navegación de la documentación de StreamRecorderApp.'
      : 'Internal search and navigation page for the StreamRecorderApp documentation.';
  }
  if (path.includes('/blog/archive')) {
    return isEs
      ? 'Archivo interno de noticias de StreamRecorderApp, excluido de la indexación.'
      : 'Internal news archive for StreamRecorderApp, excluded from indexing.';
  }
  if (path.includes('/blog/authors')) {
    return isEs
      ? 'Listado interno de autores de las noticias de StreamRecorderApp.'
      : 'Internal author listing for StreamRecorderApp news.';
  }
  const tag = path.match(/\/blog\/tags\/([^/]+)/)?.[1];
  if (tag) {
    return isEs
      ? `Listado interno de noticias de StreamRecorderApp con la etiqueta ${tag}.`
      : `Internal StreamRecorderApp news listing for the tag ${tag}.`;
  }
  return isEs
    ? 'Página auxiliar de StreamRecorderApp.'
    : 'Auxiliary page for StreamRecorderApp.';
}

export default function Layout(props) {
  const {
    children,
    noFooter,
    wrapperClassName,
    title,
    description,
  } = props;
  const { i18n } = useDocusaurusContext();
  const { pathname } = useLocation();
  const isEs = i18n.currentLocale === 'es';
  const path = normalizePath(pathname);
  const isThin = THIN_PATH.test(path);
  const isNotFound = path.includes('404');
  const noindex = isThin || isNotFound;
  const imageAlt = isEs
    ? 'StreamRecorderApp - grabador de directos open source para Chaturbate, Stripchat, AmateurTV y CamSoda'
    : 'StreamRecorderApp - open-source live stream recorder for Chaturbate, Stripchat, AmateurTV and CamSoda';
  const fallbackDescription = isThin ? thinDescription(path, isEs) : undefined;

  return (
    <LayoutProvider>
      <PageMetadata
        title={title}
        description={description || fallbackDescription}
      />
      <Head>
        {noindex && <meta name="robots" content="noindex, follow" />}
        <meta property="og:image:alt" content={imageAlt} />
        <meta name="twitter:image:alt" content={imageAlt} />
      </Head>

      <SkipToContent />
      <AnnouncementBar />
      <Navbar />

      <div
        id={SkipToContentFallbackId}
        className={clsx(
          ThemeClassNames.layout.main.container,
          ThemeClassNames.wrapper.main,
          styles.mainWrapper,
          wrapperClassName,
        )}>
        <ErrorBoundary fallback={(params) => <ErrorPageContent {...params} />}>
          {children}
        </ErrorBoundary>
      </div>

      {!noFooter && <Footer />}
    </LayoutProvider>
  );
}
