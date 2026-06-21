/**
 * Shared signup validation (mirrors accounts/validators.py).
 * Used by customer and trainer signup pages.
 */
(function (global) {
    'use strict';

    const PASSWORD_MIN_LENGTH = 8;
    const PASSWORD_SPECIAL = /[!@#$%^&*(),.?":{}|<>_\-+=[\]\\;/`~]/;
    const NAME_REGEX = /^[a-zA-Z][a-zA-Z\s'\-]{0,49}$/;
    const USERNAME_REGEX = /^[\w.@+-]+$/;

    function trim(id) {
        const el = document.getElementById(id);
        return el ? el.value.trim() : '';
    }

    function validateName(value, fieldLabel) {
        if (!value) {
            return `${fieldLabel} is required.`;
        }
        if (!NAME_REGEX.test(value)) {
            return `${fieldLabel} may only contain letters, spaces, hyphens, and apostrophes.`;
        }
        return null;
    }

    function validateUsername(username) {
        if (!username) {
            return 'Username is required.';
        }
        if (username.length < 3) {
            return 'Username must be at least 3 characters long.';
        }
        if (username.length > 150) {
            return 'Username must be 150 characters or fewer.';
        }
        if (!USERNAME_REGEX.test(username)) {
            return 'Username may only contain letters, numbers, and @/./+/-/_ characters.';
        }
        return null;
    }

    function validateEmail(email) {
        if (!email) {
            return 'Email is required.';
        }
        // RFC 5322 simplified pattern
        const emailRegex = /^[a-zA-Z0-9.!#$%&'*+/=?^_`{|}~-]+@[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?(?:\.[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?)+$/;
        if (!emailRegex.test(email)) {
            return 'Please enter a valid email address.';
        }
        return null;
    }

    function validatePassword(password) {
        if (!password) {
            return 'Password is required.';
        }
        if (password.length < PASSWORD_MIN_LENGTH) {
            return `Password must be at least ${PASSWORD_MIN_LENGTH} characters long.`;
        }
        if (!/[A-Z]/.test(password)) {
            return 'Password must contain at least one uppercase letter.';
        }
        if (!/[a-z]/.test(password)) {
            return 'Password must contain at least one lowercase letter.';
        }
        if (!/\d/.test(password)) {
            return 'Password must contain at least one number.';
        }
        if (!PASSWORD_SPECIAL.test(password)) {
            return 'Password must contain at least one special character.';
        }
        return null;
    }

    function validatePhone(phone) {
        if (!phone) {
            return 'Phone number is required.';
        }
        if (!phone.startsWith('+')) {
            return 'Phone number must include the international country code (e.g. +923001234567).';
        }
        const digits = phone.replace(/\D/g, '');
        if (digits.length < 8 || digits.length > 15) {
            return 'Please enter a valid international phone number.';
        }
        return null;
    }

    function validateSignupForm(options) {
        options = options || {};
        const requireAddress = !!options.requireAddress;

        const errors = [];
        const firstName = trim('first_name');
        const lastName = trim('last_name');
        const username = trim('username');
        const email = trim('email');
        const password = document.getElementById('password') ? document.getElementById('password').value : '';
        const password2 = document.getElementById('password2') ? document.getElementById('password2').value : '';
        const phone = trim('phone');

        const checks = [
            validateName(firstName, 'First name'),
            validateName(lastName, 'Last name'),
            validateUsername(username),
            validateEmail(email),
            validatePassword(password),
            password !== password2 ? 'Passwords do not match.' : null,
            validatePhone(phone),
        ];

        if (requireAddress) {
            const address = trim('address');
            if (!address || address.length < 10) {
                checks.push('Please enter a complete address (at least 10 characters).');
            }
        }

        checks.forEach(function (msg) {
            if (msg) {
                errors.push(msg);
            }
        });

        if (errors.length) {
            alert(errors.join('\n'));
            return false;
        }
        return true;
    }

    global.SignupValidation = {
        validateSignupForm: validateSignupForm,
    };
})(window);
