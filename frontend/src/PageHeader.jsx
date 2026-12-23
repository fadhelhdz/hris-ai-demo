import React from 'react';

export default function PageHeader({ icon, children }) {
  return (
    <h1 className="page-title">
      <span className="page-icon"><i className={`mdi mdi-${icon}`} aria-hidden="true" /></span>
      {children}
    </h1>
  );
}
