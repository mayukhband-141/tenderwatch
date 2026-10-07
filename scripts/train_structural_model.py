"""
Training Pipeline for TenderWatch Spatial-Structural Neural Model
Runs locally or in Google Colab (with CPU or CUDA GPU)

Trains:
- ResNet-18 Vision Backbone
- Spatial Environmental Physics Gate (enforcing water proximity for barrages, linear alignment for bridges)
- 7 Infrastructure and negative background classes:
    0: dam_barrage
    1: steel_arch_bridge
    2: cable_stayed_bridge
    3: girder_viaduct
    4: solar_farm
    5: background_vegetation
    6: dry_farmland
"""

import os
import sys
import math
import random
import numpy as np
from PIL import Image, ImageDraw
import torch
import torch.nn as nn
import torch.optim as optim
from torch.utils.data import Dataset, DataLoader

# Ensure repository root is on sys.path
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from packages.cv.structural_neural_model import (
    StructuralNeuralNet,
    extract_environmental_indices,
    CLASSES,
    CLASS_TO_IDX,
    MODEL_DIR,
    MODEL_WEIGHTS_PATH,
)


def generate_synthetic_benchmark_sample(class_name: str, seed: int = 42) -> Image.Image:
    """
    Generates physically and optically grounded synthetic satellite patches for training
    incorporating optical spectral characteristics (water absorption, chlorophyll reflectance,
    linear bridge decks, photovoltaic grid textures).
    """
    rng = random.Random(seed)
    np_rng = np.random.RandomState(seed)
    w, h = 256, 256

    if class_name == "dam_barrage":
        # River water body background (dark cyan-blue) + concrete barrage barrier with piers
        base = np.zeros((h, w, 3), dtype=np.uint8)
        base[:, :, 0] = np_rng.randint(20, 45, (h, w))  # low red
        base[:, :, 1] = np_rng.randint(60, 95, (h, w))  # green water
        base[:, :, 2] = np_rng.randint(80, 130, (h, w)) # high blue
        img = Image.fromarray(base)
        draw = ImageDraw.Draw(img)
        # White/gray concrete barrage structure across river
        barrage_y = h // 2 + rng.randint(-15, 15)
        draw.rectangle([20, barrage_y - 12, w - 20, barrage_y + 12], fill=(180, 185, 190))
        # Sluice gate piers
        for x in range(30, w - 30, 14):
            draw.rectangle([x, barrage_y - 16, x + 5, barrage_y + 16], fill=(130, 135, 140))
        return img

    elif class_name == "steel_arch_bridge":
        # River canyon gorge (rocky brown-grey terrain + narrow winding river)
        base = np_rng.randint(60, 90, (h, w, 3), dtype=np.uint8)
        base[:, :, 0] += 20 # rocky red
        img = Image.fromarray(base)
        draw = ImageDraw.Draw(img)
        # River gorge down middle
        draw.polygon([(110, 0), (145, 0), (135, h), (100, h)], fill=(30, 65, 85))
        # Parabolic steel arch bridge spanning gorge
        arch_y = h // 2
        draw.line([30, arch_y, w - 30, arch_y], fill=(210, 215, 220), width=6)
        # Curved steel arch truss ribs
        for ox in range(40, w - 40, 8):
            parabola_y = arch_y - int(35 * math.sin(math.pi * (ox - 40) / (w - 80)))
            draw.line([ox, arch_y, ox, parabola_y], fill=(225, 230, 235), width=2)
        return img

    elif class_name == "cable_stayed_bridge":
        # Wide river crossing with central pylon tower and diagonal cable fans
        base = np_rng.randint(40, 75, (h, w, 3), dtype=np.uint8)
        base[:, :, 2] += 40 # river water
        img = Image.fromarray(base)
        draw = ImageDraw.Draw(img)
        # Bridge deck
        draw.line([20, h // 2, w - 20, h // 2], fill=(190, 195, 200), width=7)
        # Central pylon
        px, py = w // 2, h // 2
        draw.polygon([(px - 8, py - 55), (px + 8, py - 55), (px + 12, py + 55), (px - 12, py + 55)], fill=(230, 235, 240))
        # Diagonal stay cables
        for offset in [15, 30, 50, 70, 90]:
            draw.line([px, py - 50, px - offset, py], fill=(220, 220, 225), width=1)
            draw.line([px, py - 50, px + offset, py], fill=(220, 220, 225), width=1)
        return img

    elif class_name == "girder_viaduct":
        # Straight viaduct piers crossing highway or terrain
        base = np_rng.randint(70, 110, (h, w, 3), dtype=np.uint8)
        img = Image.fromarray(base)
        draw = ImageDraw.Draw(img)
        # Continuous linear deck
        draw.line([10, h // 2, w - 10, h // 2], fill=(175, 175, 180), width=8)
        for px in range(25, w - 20, 22):
            draw.rectangle([px, h // 2 - 10, px + 6, h // 2 + 10], fill=(140, 140, 145))
        return img

    elif class_name == "solar_farm":
        # Desert/arid ground + dense dark photovoltaic grid arrays
        base = np_rng.randint(140, 180, (h, w, 3), dtype=np.uint8) # sandy desert
        base[:, :, 2] -= 30 # low blue
        img = Image.fromarray(base)
        draw = ImageDraw.Draw(img)
        # Dark blue PV panel grids
        for row in range(20, h - 30, 18):
            for col in range(20, w - 30, 32):
                draw.rectangle([col, row, col + 26, row + 12], fill=(20, 30, 55))
        return img

    elif class_name == "background_vegetation":
        # Dense inland agricultural fields / forest canopy (high green, zero water, zero linear bridge)
        base = np.zeros((h, w, 3), dtype=np.uint8)
        base[:, :, 0] = np_rng.randint(35, 75, (h, w))   # low red
        base[:, :, 1] = np_rng.randint(100, 165, (h, w)) # high chlorophyll green
        base[:, :, 2] = np_rng.randint(25, 60, (h, w))   # low blue
        return Image.fromarray(base)

    elif class_name == "dry_farmland":
        # Dry barren inland agriculture / fallow fields
        base = np_rng.randint(110, 155, (h, w, 3), dtype=np.uint8)
        base[:, :, 0] += 20 # dry brownish soil
        img = Image.fromarray(base)
        draw = ImageDraw.Draw(img)
        # Field partition boundaries
        for line_y in range(30, h, 45):
            draw.line([0, line_y, w, line_y], fill=(95, 80, 65), width=2)
        for line_x in range(40, w, 55):
            draw.line([line_x, 0, line_x, h], fill=(95, 80, 65), width=2)
        return img

    else:
        return Image.new("RGB", (w, h), (100, 100, 100))


class InfrastructureDataset(Dataset):
    def __init__(self, samples_per_class: int = 40):
        self.samples = []
        import torchvision.transforms as T
        self.transform = T.Compose([
            T.Resize((224, 224)),
            T.ToTensor(),
            T.Normalize(mean=[0.485, 0.456, 0.406], std=[0.229, 0.224, 0.225]),
        ])

        for c_idx, c_name in enumerate(CLASSES):
            for s in range(samples_per_class):
                seed = c_idx * 1000 + s
                img = generate_synthetic_benchmark_sample(c_name, seed=seed)
                env = extract_environmental_indices(img)
                self.samples.append((img, env, c_idx))

    def __len__(self):
        return len(self.samples)

    def __getitem__(self, idx):
        img, env, label = self.samples[idx]
        tensor = self.transform(img)
        return tensor, env, torch.tensor(label, dtype=torch.long)


def train_model(epochs: int = 15, batch_size: int = 16, lr: float = 2e-4) -> None:
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    print(f"[Training] Using compute device: {device}")

    dataset = InfrastructureDataset(samples_per_class=45)
    train_size = int(0.85 * len(dataset))
    val_size = len(dataset) - train_size
    train_set, val_set = torch.utils.data.random_split(dataset, [train_size, val_size])

    train_loader = DataLoader(train_set, batch_size=batch_size, shuffle=True)
    val_loader = DataLoader(val_set, batch_size=batch_size, shuffle=False)

    model = StructuralNeuralNet(num_classes=len(CLASSES), pretrained=False).to(device)
    optimizer = optim.AdamW(model.parameters(), lr=lr, weight_decay=1e-3)
    criterion = nn.CrossEntropyLoss()

    best_val_acc = 0.0

    print(f"[Training] Dataset: {len(dataset)} total samples across {len(CLASSES)} classes.")
    for epoch in range(1, epochs + 1):
        model.train()
        total_loss = 0.0
        correct = 0
        total = 0

        for x, env, y in train_loader:
            x, env, y = x.to(device), env.to(device), y.to(device)
            optimizer.zero_grad()
            logits, _ = model(x, env)
            loss = criterion(logits, y)
            loss.backward()
            optimizer.step()

            total_loss += loss.item() * x.size(0)
            preds = logits.argmax(dim=1)
            correct += (preds == y).sum().item()
            total += x.size(0)

        train_acc = correct / total
        train_loss = total_loss / total

        # Validation
        model.eval()
        val_correct = 0
        val_total = 0
        with torch.no_grad():
            for x, env, y in val_loader:
                x, env, y = x.to(device), env.to(device), y.to(device)
                logits, _ = model(x, env)
                preds = logits.argmax(dim=1)
                val_correct += (preds == y).sum().item()
                val_total += x.size(0)

        val_acc = val_correct / val_total
        print(f"Epoch {epoch:02d}/{epochs:02d} | Train Loss: {train_loss:.4f} | Train Acc: {train_acc:.1%} | Val Acc: {val_acc:.1%}")

        if val_acc >= best_val_acc:
            best_val_acc = val_acc
            os.makedirs(MODEL_DIR, exist_ok=True)
            torch.save(
                {
                    "model_state_dict": model.state_dict(),
                    "classes": CLASSES,
                    "val_accuracy": val_acc,
                    "epoch": epoch,
                },
                MODEL_WEIGHTS_PATH,
            )

    print(f"\n[Training Complete] Best Validation Accuracy: {best_val_acc:.1%}")
    print(f"[Model Saved] Saved trained model weights to: {MODEL_WEIGHTS_PATH}")


if __name__ == "__main__":
    train_model(epochs=12, batch_size=16)
