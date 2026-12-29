import React from 'react';
import Link from '@docusaurus/Link';
import styles from './LegalNotice.module.css';

const COPY = {
  en: {
    label: 'Responsible recording notice',
    title: 'Public is not permission to record.',
    age: '18+',
    body:
      'Automated recording may violate platform terms and creators’ rights. Use StreamRecorderApp only for content you are allowed to record, and follow the terms of each platform and the law where you live.',
    terms: 'Platform terms:',
    links: [
      ['Chaturbate', 'https://chaturbate.com/terms/'],
      ['Stripchat', 'https://stripchat.com/terms'],
      ['CamSoda', 'https://www.camsoda.com/help/safety-security'],
      ['AmateurTV', 'https://es.amateur.tv/web/conditions'],
    ],
    guide: 'Read the responsible-use guide',
    guideTo: '/docs/responsible-use',
  },
  es: {
    label: 'Aviso de grabación responsable',
    title: 'Que sea público no significa permiso para grabar.',
    age: '18+',
    body:
      'La grabación automatizada puede incumplir los términos de las plataformas y los derechos de las creadoras. Usa StreamRecorderApp solo con contenido que tengas permiso para grabar y respeta los términos de cada plataforma y la ley de tu país.',
    terms: 'Términos de las plataformas:',
    links: [
      ['Chaturbate', 'https://chaturbate.com/terms/'],
      ['Stripchat', 'https://stripchat.com/terms'],
      ['CamSoda', 'https://www.camsoda.com/help/safety-security'],
      ['AmateurTV', 'https://es.amateur.tv/web/conditions'],
    ],
    guide: 'Leer la guía de uso responsable',
    guideTo: '/docs/responsible-use',
  },
};

export default function LegalNotice({ locale = 'en' }) {
  const copy = COPY[locale] || COPY.en;
  return (
    <aside className={styles.notice} aria-label={copy.label}>
      <div className={styles.headingRow}>
        <span className={styles.age}>{copy.age}</span>
        <strong className={styles.title}>{copy.title}</strong>
      </div>
      <p className={styles.body}>{copy.body}</p>
      <p className={styles.links}>
        <span>{copy.terms}</span>{' '}
        {copy.links.map(([name, href], index) => (
          <React.Fragment key={name}>
            {index > 0 && <span aria-hidden="true"> · </span>}
            <a href={href} target="_blank" rel="noopener noreferrer">
              {name}
            </a>
          </React.Fragment>
        ))}
        <span aria-hidden="true"> · </span>
        <Link to={copy.guideTo}>{copy.guide}</Link>
      </p>
    </aside>
  );
}
