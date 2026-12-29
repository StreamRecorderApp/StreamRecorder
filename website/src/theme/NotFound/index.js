import React from 'react';
import Link from '@docusaurus/Link';
import useDocusaurusContext from '@docusaurus/useDocusaurusContext';
import { translate } from '@docusaurus/Translate';
import Layout from '@theme/Layout';
import Heading from '@theme/Heading';

export default function NotFound() {
  const { i18n } = useDocusaurusContext();
  const isEs = i18n.currentLocale === 'es';
  const title = translate({
    id: 'theme.NotFound.title',
    message: 'Page Not Found',
  });
  const description = isEs
    ? 'La página solicitada de la documentación de StreamRecorderApp no existe. Usa la búsqueda o empieza por la documentación.'
    : 'The requested StreamRecorderApp documentation page does not exist. Use search or start from the documentation index.';
  return (
    <Layout title={title} description={description}>
      <main className="container margin-vert--xl">
        <div className="row">
          <div className="col col--6 col--offset-3">
            <Heading as="h1" className="hero__title">
              {title}
            </Heading>
            <p>
              {isEs
                ? 'No encontramos esa página. Puede haberse movido al pasar el sitio a URLs canónicas con barra final.'
                : 'We could not find that page. It may have moved when the site switched to canonical trailing-slash URLs.'}
            </p>
            <p>
              {isEs ? (
                <>
                  Usa el buscador de arriba, empieza por la{' '}
                  <Link to="/">página de inicio</Link> o abre la{' '}
                  <Link to="/docs/">documentación</Link>. Si el enlace viene de otro sitio,
                  debe apuntar a la dirección con barra final.
                </>
              ) : (
                <>
                  Use the search box above, start from the{' '}
                  <Link to="/">home page</Link>, or open the{' '}
                  <Link to="/docs/">documentation index</Link>. If a link from another site is
                  broken, it should point to the trailing-slash version of the address.
                </>
              )}
            </p>
          </div>
        </div>
      </main>
    </Layout>
  );
}
