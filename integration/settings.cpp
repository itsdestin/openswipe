// SPDX-FileCopyrightText: 2026 Destin Moss <https://youcoded.ai>
//
// SPDX-License-Identifier: MIT

// OpenSwipe settings window: keyboard width/height and the extra keys row. It writes the same
// JSON file integration/settings.py reads at keyboard start; nothing here touches KDE settings.
#include <QApplication>
#include <QCheckBox>
#include <QDialog>
#include <QDialogButtonBox>
#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QFormLayout>
#include <QFrame>
#include <QJsonDocument>
#include <QJsonObject>
#include <QLabel>
#include <QPushButton>
#include <QSaveFile>
#include <QSlider>
#include <QStandardPaths>
#include <QVBoxLayout>

namespace {
constexpr int kDefaultWidth = 100;
constexpr int kDefaultHeight = 100;
constexpr bool kDefaultExtraKeys = false;

QString settingsPath()
{
    return QStandardPaths::writableLocation(QStandardPaths::GenericConfigLocation)
        + QStringLiteral("/swipe-keyboard/settings.json");
}

int clamp(int value, int low, int high)
{
    return qBound(low, value, high);
}

QJsonObject readSettings()
{
    QJsonObject values;
    QFile file(settingsPath());
    if (file.open(QIODevice::ReadOnly)) {
        const auto document = QJsonDocument::fromJson(file.readAll());
        if (document.isObject())
            values = document.object();
    }
    values[QStringLiteral("width")] = clamp(values.value(QStringLiteral("width")).toInt(kDefaultWidth), 30, 100);
    values[QStringLiteral("height")] = clamp(values.value(QStringLiteral("height")).toInt(kDefaultHeight), 40, 100);
    values[QStringLiteral("extraKeys")] = values.value(QStringLiteral("extraKeys")).toBool(kDefaultExtraKeys);
    return values;
}

bool writeSettings(int width, int height, bool extraKeys)
{
    const QString path = settingsPath();
    if (!QDir().mkpath(QFileInfo(path).absolutePath()))
        return false;
    QJsonObject values;
    values[QStringLiteral("width")] = width;
    values[QStringLiteral("height")] = height;
    values[QStringLiteral("extraKeys")] = extraKeys;
    QSaveFile file(path);
    if (!file.open(QIODevice::WriteOnly))
        return false;
    file.write(QJsonDocument(values).toJson(QJsonDocument::Indented));
    return file.commit();
}
} // namespace

class SettingsDialog : public QDialog
{
public:
    SettingsDialog()
    {
        setWindowTitle(tr("OpenSwipe keyboard settings"));
        const QJsonObject values = readSettings();

        m_width = new QSlider(Qt::Horizontal, this);
        m_width->setRange(30, 100);
        m_width->setValue(values.value(QStringLiteral("width")).toInt());
        m_widthLabel = new QLabel(this);
        m_height = new QSlider(Qt::Horizontal, this);
        m_height->setRange(40, 100);
        m_height->setValue(values.value(QStringLiteral("height")).toInt());
        m_heightLabel = new QLabel(this);
        m_extraKeys = new QCheckBox(tr("Extra keys row (arrows, copy, cut, paste, undo, select all)"), this);
        m_extraKeys->setChecked(values.value(QStringLiteral("extraKeys")).toBool());

        m_preview = new QFrame(this);
        m_preview->setObjectName(QStringLiteral("preview"));

        auto *previewArea = new QFrame(this);
        previewArea->setMinimumSize(480, 150);
        previewArea->setMaximumHeight(150);
        previewArea->setStyleSheet(QStringLiteral("QFrame { background: palette(base); border: 1px solid palette(mid); }"));
        auto *previewLayout = new QVBoxLayout(previewArea);
        previewLayout->addStretch();
        previewLayout->addWidget(m_preview, 0, Qt::AlignHCenter);
        previewLayout->addStretch();
        m_preview->setStyleSheet(QStringLiteral("QFrame#preview { background: palette(mid); border-radius: 6px; }"));

        auto *form = new QFormLayout;
        form->addRow(tr("Width"), m_width);
        form->addRow(QString(), m_widthLabel);
        form->addRow(tr("Height"), m_height);
        form->addRow(QString(), m_heightLabel);
        form->addRow(m_extraKeys);

        auto *note = new QLabel(tr("Changes apply the next time the keyboard starts."), this);
        note->setWordWrap(true);

        auto *buttons = new QDialogButtonBox(QDialogButtonBox::Save | QDialogButtonBox::Cancel | QDialogButtonBox::Reset, this);
        connect(buttons, &QDialogButtonBox::accepted, this, [this] {
            if (writeSettings(m_width->value(), m_height->value(), m_extraKeys->isChecked()))
                accept();
        });
        connect(buttons, &QDialogButtonBox::rejected, this, &QDialog::reject);
        connect(buttons->button(QDialogButtonBox::Reset), &QPushButton::clicked, this, [this] {
            m_width->setValue(kDefaultWidth);
            m_height->setValue(kDefaultHeight);
            m_extraKeys->setChecked(kDefaultExtraKeys);
        });

        auto *layout = new QVBoxLayout(this);
        layout->addLayout(form);
        layout->addWidget(previewArea);
        layout->addWidget(note);
        layout->addWidget(buttons);

        connect(m_width, &QSlider::valueChanged, this, &SettingsDialog::refresh);
        connect(m_height, &QSlider::valueChanged, this, &SettingsDialog::refresh);
        refresh();
    }

private:
    void refresh()
    {
        m_widthLabel->setText(tr("%1% of the screen width").arg(m_width->value()));
        m_heightLabel->setText(tr("%1% of the stock keyboard height").arg(m_height->value()));
        const int areaWidth = 480;
        const int areaHeight = 132;
        m_preview->setFixedSize(areaWidth * m_width->value() / 100,
                               areaHeight * m_height->value() / 100);
    }

    QSlider *m_width;
    QSlider *m_height;
    QLabel *m_widthLabel;
    QLabel *m_heightLabel;
    QCheckBox *m_extraKeys;
    QFrame *m_preview;
};

int main(int argc, char **argv)
{
    QApplication app(argc, argv);
    QApplication::setApplicationName(QStringLiteral("OpenSwipe"));
    SettingsDialog dialog;
    return dialog.exec();
}
