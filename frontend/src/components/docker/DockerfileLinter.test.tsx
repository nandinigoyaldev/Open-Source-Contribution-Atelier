import { fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import DockerfileLinterSection, { LintIssue } from './DockerfileLinter';

const issues: LintIssue[] = [
  {
    line: 1,
    message: 'Use a specific base image version.',
    rule: 'dl-base-tag-latest',
    snippet: 'FROM ubuntu:latest',
  },
  {
    line: 3,
    message: 'Avoid unnecessary blank lines.',
    rule: 'dl-run-clean-cache',
    snippet: '(blank line)',
  },
];

describe('DockerfileLinterSection', () => {
  it('displays the line number and offending snippet', () => {
    render(
      <DockerfileLinterSection
        title="Dockerfile Errors"
        severity="Error"
        issues={issues}
        onIssueClick={vi.fn()}
      />,
    );

    expect(screen.getByText('Line 1')).toBeTruthy();
    expect(screen.getByText('FROM ubuntu:latest')).toBeTruthy();
    expect(screen.getByText('(blank line)')).toBeTruthy();
  });

  it('calls onIssueClick with the selected finding line', () => {
    const onIssueClick = vi.fn();

    render(
      <DockerfileLinterSection
        title="Dockerfile Errors"
        severity="Error"
        issues={issues}
        onIssueClick={onIssueClick}
      />,
    );

    fireEvent.click(
      screen.getByRole('button', {
        name: /Go to line 3/,
      }),
    );

    expect(onIssueClick).toHaveBeenCalledWith(3);
  });
});

import { getLineRange, getLineSnippet } from './dockerfileLinterUtils';

describe('Dockerfile line mapping utilities', () => {
  it('returns the correct snippet for a 1-based line number', () => {
    expect(getLineSnippet('FROM ubuntu\nRUN apt-get update', 2)).toBe('RUN apt-get update');
  });

  it('preserves trailing blank lines when mapping line numbers', () => {
    const content = 'FROM ubuntu\nRUN apt-get update\n\n';
    expect(content.split('\n')).toHaveLength(4);
    expect(getLineSnippet(content, 4)).toBe('(blank line)');
  });

  it('returns the correct character range for a selected line', () => {
    const content = 'FROM ubuntu\nRUN apt-get update';
    expect(getLineRange(content, 2)).toEqual({
      start: 12,
      end: 30,
    });
  });

  it('returns null for an invalid line number', () => {
    expect(getLineRange('FROM ubuntu', 0)).toBeNull();
    expect(getLineRange('FROM ubuntu', 2)).toBeNull();
  });
});

