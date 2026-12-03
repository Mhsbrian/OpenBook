/*
 * Copyright (C) 2026 The OpenBook Authors
 * SPDX-License-Identifier: Apache-2.0
 */
package dev.openbook.test.chosenicons;

import android.hardware.biometrics.BiometricManager.Authenticators;
import android.hardware.biometrics.BiometricPrompt;
import android.os.CancellationSignal;
import android.util.Log;

/**
 * Shows a biometric prompt when it resumes. With OpenBookChosenIconsBiometricOverlay enabled, the
 * prompt draws this activity's icon (the app's) through IconProvider.getOriginalIcon.
 */
public class BioActivity extends FixtureActivity {
    private CancellationSignal mCancel;

    @Override
    protected void onResume() {
        super.onResume();
        if (mCancel != null) return;
        mCancel = new CancellationSignal();
        new BiometricPrompt.Builder(this)
                .setTitle("Icon Fixture")
                .setAllowedAuthenticators(Authenticators.BIOMETRIC_WEAK | Authenticators.DEVICE_CREDENTIAL)
                .build()
                .authenticate(mCancel, getMainExecutor(), new BiometricPrompt.AuthenticationCallback() {
                    @Override
                    public void onAuthenticationError(int code, CharSequence message) {
                        Log.i("ChosenIconsFixture", "biometric prompt ended: " + code + " " + message);
                        mCancel = null;
                    }
                });
        Log.i("ChosenIconsFixture", "biometric prompt requested");
    }
}
