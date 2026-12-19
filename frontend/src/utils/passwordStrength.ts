const COMMON_PASSWORDS = [
  "password",
  "password123",
  "password1",
  "passw0rd",
  "admin",
  "admin123",
  "administrator",
  "qwerty",
  "qwerty123",
  "qwertyuiop",
  "123456",
  "12345678",
  "123456789",
  "12345",
  "1234",
  "123",
  "abc123",
  "abcd1234",
  "letmein",
  "letmein123",
  "welcome",
  "welcome123",
  "monkey",
  "monkey123",
  "dragon",
  "dragon123",
  "master",
  "master123",
  "hello",
  "hello123",
  "freedom",
  "freedom123",
  "whatever",
  "whatever123",
  "trustno1",
];

export interface PasswordStrength {
  score: number; // 0-4 (0=weak, 4=strong)
  label: string;
  color: string;
  entropyBits: number;
  suggestions: string[];
}

export function calculatePasswordEntropy(password: string): number {
  if (!password) return 0;
  let poolSize = 0;
  if (/[a-z]/.test(password)) poolSize += 26;
  if (/[A-Z]/.test(password)) poolSize += 26;
  if (/\d/.test(password)) poolSize += 10;
  if (/[^a-zA-Z0-9]/.test(password)) poolSize += 33;
  if (poolSize === 0) return 0;
  return Math.round(password.length * Math.log2(poolSize));
}

// Offline cracking assumption: an attacker can try 10 billion (1e10)
// guesses per second. Crack time is derived from the password's entropy.
export function estimateCrackTimeSeconds(password: string): number {
  const entropy = calculatePasswordEntropy(password);
  return Math.pow(2, entropy) / 1e10;
}

export function formatCrackTime(seconds: number): string {
  if (seconds < 1) return "less than a second";
  if (seconds < 60) return `${Math.round(seconds)} seconds`;
  const minutes = seconds / 60;
  if (minutes < 60) return `${Math.round(minutes)} minutes`;
  const hours = minutes / 60;
  if (hours < 24) return `${Math.round(hours)} hours`;
  const days = hours / 24;
  if (days < 365) {
    const roundedDays = Math.round(days);
    if (roundedDays === 1) return "1 day";
    return `${roundedDays} days`;
  }
  const years = days / 365;
  if (years < 100) return `${Math.round(years)} years`;
  // Very large estimates print as silly values (like "1.1e+22 centuries"
  // or "Infinity centuries"), so cap them with a plain label instead.
  if (years >= 100000000) return "more than 100 million years";
  const centuries = Math.round(years / 100);
  if (centuries === 1) return "1 century";
  return `${centuries} centuries`;
}

export function checkPasswordStrength(password: string): PasswordStrength {
  let score = 0;
  const suggestions: string[] = [];

  //  Check if password is empty
  if (!password) {
    return {
      score: 0,
      label: "Empty",
      color: "#9e9e9e",
      entropyBits: 0,
      suggestions: ["Enter a password"],
    };
  }

  //  Check against common passwords (immediate fail)
  if (COMMON_PASSWORDS.includes(password.toLowerCase())) {
    return {
      score: 0,
      label: "Weak",
      color: "#f44336",
      entropyBits: calculatePasswordEntropy(password),
      suggestions: [
        "This password is too common. Choose a more unique password.",
      ],
    };
  }

  //  Check length
  if (password.length < 8) {
    suggestions.push("Use at least 8 characters");
  } else if (password.length >= 12) {
    score += 1;
  }

  //  Check for lowercase
  if (/[a-z]/.test(password)) {
    score += 1;
  } else {
    suggestions.push("Add lowercase letters");
  }

  //  Check for uppercase
  if (/[A-Z]/.test(password)) {
    score += 1;
  } else {
    suggestions.push("Add uppercase letters");
  }

  // ✅ Check for numbers
  if (/\d/.test(password)) {
    score += 1;
  } else {
    suggestions.push("Add numbers");
  }

  //  Check for special characters
  if (/[^a-zA-Z0-9]/.test(password)) {
    score += 1;
  } else {
    suggestions.push("Add special characters (!@#$%^&*)");
  }

  //  Normalize score (0-4)
  score = Math.min(score, 4);

  //  Additional checks for weak patterns
  if (
    password.length >= 6 &&
    /^(?=.*[a-z])(?=.*[A-Z])(?=.*\d)/.test(password)
  ) {
    // If it passes basic checks but is still weak
    const repeated = /(.)\1{2,}/.test(password); // repeated chars
    const sequential =
      /(012|123|234|345|456|567|678|789|890|abc|bcd|cde|def|efg|fgh|ghi|hij|ijk|jkl|klm|lmn|mno|nop|opq|pqr|qrs|rst|stu|tuv|uvw|vwx|wxy|xyz)/i.test(
        password,
      );

    if (repeated || sequential) {
      score = Math.min(score, 2);
      suggestions.push("Avoid repeated or sequential characters");
    }
  }

  //  Determine label and color
  const labels = ["Weak", "Fair", "Good", "Strong", "Very Strong"];
  const colors = ["#f44336", "#FF9800", "#FFC107", "#8BC34A", "#4CAF50"];

  return {
    score,
    label: labels[score] || "Weak",
    color: colors[score] || "#f44336",
    entropyBits: calculatePasswordEntropy(password),
    suggestions: suggestions.slice(0, 3),
  };
}